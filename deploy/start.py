import os, shutil
from pathlib import Path
os.umask(0o077)
p=Path('/data/WhatsApp-Assistente/painel'); p.mkdir(parents=True,exist_ok=True)
for f in Path('/app/painel').iterdir():
 if f.is_file(): shutil.copyfile(f,p/f.name)
 elif f.is_dir() and f.name!='__pycache__': shutil.copytree(f,p/f.name,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__'))
os.chdir(p)
if os.environ.get('RUN_BRIDGE', '1') != '1':
 os.execvp('python',['python','/data/WhatsApp-Assistente/painel/server.py'])
os.execvp('supervisord',['supervisord','-c','/app/deploy/supervisord.conf'])
