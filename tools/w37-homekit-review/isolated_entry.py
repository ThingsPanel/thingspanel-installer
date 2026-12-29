"""Only enter the review runtime after checking the launched sandbox."""
import os,sys
from pathlib import Path
if len(sys.argv)!=3 or sys.argv[1] not in ('broker','bridge'):raise SystemExit(1)
uid=65533 if sys.argv[1]=='broker' else 65534
if os.getuid()!=uid or os.getgid()!=uid:raise SystemExit('isolated identity required')
if int(next(x.split()[1] for x in Path('/proc/self/status').read_text().splitlines() if x.startswith('CapEff:')),16)!=0:raise SystemExit('zero capabilities required')
if len([x for x in os.listdir('/proc') if x.isdigit()])>4:raise SystemExit('private PID namespace required')
sys.path.insert(0,str(Path(__file__).resolve().parent))
from review_runtime import main
main()
