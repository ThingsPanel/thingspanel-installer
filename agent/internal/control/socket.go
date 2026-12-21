//go:build linux || darwin

package control

import (
	"fmt"
	"net"
	"os"
	"strings"
	"syscall"
)

// ListenPrivate serves a Unix socket readable only by its owner, replacing a stale socket of a previous run.
func ListenPrivate(path string) (net.Listener, error) {
	if info, err := os.Lstat(path); err == nil && info.Mode()&os.ModeSocket != 0 {
		_ = os.Remove(path)
	}
	oldMask := syscall.Umask(0177)
	defer syscall.Umask(oldMask)
	return net.Listen("unix", path)
}

func ReadToken(path string) (string, error) {
	info, err := os.Lstat(path)
	if err != nil || !info.Mode().IsRegular() || info.Mode().Perm()&0077 != 0 {
		return "", fmt.Errorf("token file must be a regular file with mode 0600")
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		return "", err
	}
	token := strings.TrimSpace(string(raw))
	if len(token) < 32 {
		return "", fmt.Errorf("token must be at least 32 characters")
	}
	return token, nil
}
