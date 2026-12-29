"""Derived HAP-python 4.9.2 pairing handler methods (Apache-2.0).
Upstream: https://github.com/ikalchev/HAP-python ; license bundled. Changes:
fixed wire widths, session bytes preserved during HKDF; scope pair setup to
one active socket. Existing HAP cryptographic semantics remain unchanged.
"""
import logging,time,uuid
from http import HTTPStatus
from typing import Dict
from pyhap import tlv
from pyhap.const import HAP_PERMISSIONS,HAP_SERVER_STATUS
from pyhap.hap_handler import HAPServerHandler,HAP_TLV_TAGS,HAP_TLV_STATES,HAP_TLV_ERRORS
from pyhap.hap_crypto import hap_hkdf
from chacha20poly1305_reuseable import ChaCha20Poly1305Reusable as ChaCha20Poly1305
from cryptography.exceptions import InvalidSignature,InvalidTag
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
logger=logging.getLogger(__name__)

class ScopedPairHandler(HAPServerHandler):
    def handle_pairing(self):
        d=self.accessory_handler
        if d.state.paired or d.enrollment_consumed or time.monotonic()>=d.enrollment_deadline:
            self._send_authentication_error_tlv_response(HAP_TLV_STATES.M2);return
        if not self.request_body or len(self.request_body)>4096:
            self._send_authentication_error_tlv_response(HAP_TLV_STATES.M2);return
        parsed=tlv.decode(self.request_body);step=parsed.get(HAP_TLV_TAGS.SEQUENCE_NUM)
        if step==HAP_TLV_STATES.M1 and getattr(d,'pair_session',None) is None:
            d.pair_session=self;self._pair_state=3
        elif getattr(d,'pair_session',None) is self and step==HAP_TLV_STATES.M3 and getattr(self,'_pair_state',0)==3:
            self._pair_state=5
        elif getattr(d,'pair_session',None) is self and step==HAP_TLV_STATES.M5 and getattr(self,'_pair_state',0)==5:
            self._pair_state=0
        else:
            self._send_authentication_error_tlv_response(HAP_TLV_STATES.M2);return
        try:super().handle_pairing()
        finally:
            if step==HAP_TLV_STATES.M5:
                d.srp_verifier=None

    def _pairing_one(self) -> None:
        """Send the SRP salt and public key to the client.

        The SRP verifier is created at this step.
        """
        logger.debug("%s: Pairing [1/5]", self.client_address)
        self.accessory_handler.setup_srp_verifier()
        salt, B = self.accessory_handler.srp_verifier.get_challenge()

        data = tlv.encode(
            HAP_TLV_TAGS.SEQUENCE_NUM,
            HAP_TLV_STATES.M2,
            HAP_TLV_TAGS.SALT,
            salt,
            HAP_TLV_TAGS.PUBLIC_KEY,
            B.to_bytes(384,"big"),
        )
        self._send_tlv_pairing_response(data)

    def _pairing_two(self, tlv_objects: Dict[bytes, bytes]) -> None:
        """Obtain the challenge from the client (A) and client's proof that it
        knows the password (M). Verify M and generate the server's proof based on
        A (H_AMK). Send the H_AMK to the client.

        @param tlv_objects: The TLV data received from the client.
        @type tlv_object: dict
        """
        logger.debug("%s: Pairing [2/5]", self.client_address)
        A = tlv_objects[HAP_TLV_TAGS.PUBLIC_KEY]
        M = tlv_objects[HAP_TLV_TAGS.PASSWORD_PROOF]
        verifier = self.accessory_handler.srp_verifier
        try:
            verifier.set_A(A)
            hamk = verifier.verify(M)
        except (ValueError,TypeError):
            hamk = None

        if hamk is None:  # Probably the provided pincode was wrong.
            self._pair_state=0
            self.accessory_handler.srp_verifier=None
            self._send_authentication_error_tlv_response(HAP_TLV_STATES.M4)
            return

        data = tlv.encode(
            HAP_TLV_TAGS.SEQUENCE_NUM,
            HAP_TLV_STATES.M4,
            HAP_TLV_TAGS.PASSWORD_PROOF,
            hamk,
        )
        self._send_tlv_pairing_response(data)

    def _pairing_three(self, tlv_objects: Dict[bytes, bytes]) -> None:
        """Expand the SRP session key to obtain a new key. Use it to verify and decrypt
            the recieved data. Continue to step four.

        @param tlv_objects: The TLV data received from the client.
        @type tlv_object: dict
        """
        logger.debug("%s: Pairing [3/5]", self.client_address)
        encrypted_data = tlv_objects[HAP_TLV_TAGS.ENCRYPTED_DATA]

        session_key = self.accessory_handler.srp_verifier.session_bytes()
        hkdf_enc_key = hap_hkdf(
            session_key, self.PAIRING_3_SALT, self.PAIRING_3_INFO
        )

        cipher = ChaCha20Poly1305(hkdf_enc_key)
        try:
            decrypted_data = cipher.decrypt(
                self.PAIRING_3_NONCE, bytes(encrypted_data), b""
            )
        except InvalidTag:
            self._send_authentication_error_tlv_response(HAP_TLV_STATES.M6)
            return

        dec_tlv_objects = tlv.decode(bytes(decrypted_data))
        client_username_bytes = dec_tlv_objects[HAP_TLV_TAGS.USERNAME]
        client_ltpk = dec_tlv_objects[HAP_TLV_TAGS.PUBLIC_KEY]
        client_proof = dec_tlv_objects[HAP_TLV_TAGS.PROOF]

        self._pairing_four(
            client_username_bytes, client_ltpk, client_proof, hkdf_enc_key
        )

    def _pairing_four(
        self,
        client_username_bytes: bytes,
        client_ltpk: bytes,
        client_proof: bytes,
        encryption_key: bytes,
    ) -> None:
        """Expand the SRP session key to obtain a new key.
            Use it to verify that the client's proof of the private key. Continue to
            step five.

        @param client_username: The client's username.
        @type client_username: bytes.

        @param client_ltpk: The client's public key.
        @type client_ltpk: bytes

        @param client_proof: The client's proof of password.
        @type client_proof: bytes

        @param encryption_key: The encryption key for this step.
        @type encryption_key: bytes
        """
        logger.debug("%s: Pairing [4/5]", self.client_address)
        session_key = self.accessory_handler.srp_verifier.session_bytes()
        output_key = hap_hkdf(
            session_key, self.PAIRING_4_SALT, self.PAIRING_4_INFO
        )

        data = output_key + client_username_bytes + client_ltpk
        verifying_key = ed25519.Ed25519PublicKey.from_public_bytes(client_ltpk)

        try:
            verifying_key.verify(client_proof, data)
        except InvalidSignature:
            logger.error("Bad signature, abort.")
            raise

        self._pairing_five(client_username_bytes, client_ltpk, encryption_key)

    def _pairing_five(
        self, client_username_bytes: bytes, client_ltpk: bytes, encryption_key: bytes
    ) -> None:
        """At that point we know the client has the accessory password and has a valid key
        pair. Add it as a pair and send a sever proof.

        Parameters are as for _pairing_four.
        """
        logger.debug("%s: Pairing [5/5]", self.client_address)
        session_key = self.accessory_handler.srp_verifier.session_bytes()
        output_key = hap_hkdf(
            session_key, self.PAIRING_5_SALT, self.PAIRING_5_INFO
        )

        server_public = self.state.public_key.public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        mac = self.state.mac.encode()

        material = output_key + mac + server_public
        private_key = self.state.private_key
        server_proof = private_key.sign(material)

        message = tlv.encode(
            HAP_TLV_TAGS.USERNAME,
            mac,
            HAP_TLV_TAGS.PUBLIC_KEY,
            server_public,
            HAP_TLV_TAGS.PROOF,
            server_proof,
        )

        cipher = ChaCha20Poly1305(encryption_key)
        aead_message = bytes(cipher.encrypt(self.PAIRING_5_NONCE, bytes(message), b""))

        client_username_str = client_username_bytes.decode("utf-8")
        client_uuid = uuid.UUID(client_username_str)
        logger.debug("Finishing owner-approved pairing")
        should_confirm = self.accessory_handler.pair(
            client_username_bytes, client_ltpk, HAP_PERMISSIONS.ADMIN
        )

        if not should_confirm:
            self.send_response_with_status(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                HAP_SERVER_STATUS.INVALID_VALUE_IN_REQUEST,
            )
            return

        tlv_data = tlv.encode(
            HAP_TLV_TAGS.SEQUENCE_NUM,
            HAP_TLV_STATES.M6,
            HAP_TLV_TAGS.ENCRYPTED_DATA,
            aead_message,
        )
        assert self.response is not None  # nosec
        self.response.pairing_changed = True
        self._send_tlv_pairing_response(tlv_data)

