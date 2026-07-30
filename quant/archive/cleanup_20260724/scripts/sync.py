"""
XNLH Code Sync
===============
Sync code between local (D:/XNLH) and server (43.160.193.84) using Git dynamic file list.

Usage:
  python sync.py push    # Upload local code to server
  python sync.py pull    # Download server code to local
  python sync.py status  # Show differences/files to sync
"""
import os
import sys
import subprocess

SERVER = 'ubuntu@43.160.193.84'
REMOTE_BASE = '/opt/xnlh'
PORT = '2222'

# Resolve local repository root (D:/XNLH)
LOCAL_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))

def get_sync_files():
    """Retrieve all tracked and untracked-but-not-ignored files under quant/ directory."""
    try:
        # Get tracked files
        res_tracked = subprocess.run(['git', 'ls-files'], cwd=LOCAL_REPO_ROOT, capture_output=True, text=True, check=True)
        # Get untracked but not ignored files
        res_untracked = subprocess.run(['git', 'ls-files', '--others', '--exclude-standard'], cwd=LOCAL_REPO_ROOT, capture_output=True, text=True, check=True)
        
        all_files = sorted(list(set(res_tracked.stdout.splitlines() + res_untracked.stdout.splitlines())))
        
        # Filter to only sync files under quant/ directory and exclude caches and archived files
        sync_files = []
        for f in all_files:
            if f.startswith('quant/'):
                # Exclude python cache, archived scripts, logs, databases, and venv files
                if '__pycache__' in f or f.endswith(('.pyc', '.pyo', '.db')) or 'quant/archive/' in f or 'quant/data/' in f:
                    continue
                sync_files.append(f)
        return sync_files
    except Exception as e:
        print(f"Error querying git repository files: {e}")
        return []

def push():
    """Upload local code to server using a single compressed archive."""
    files = get_sync_files()
    print(f'Pushing {len(files)} files to server using compressed archive...')
    
    import tarfile
    import tempfile
    
    # Create a temporary tar file locally
    fd, temp_tar = tempfile.mkstemp(suffix=".tar.gz")
    os.close(fd)
    
    try:
        with tarfile.open(temp_tar, "w:gz") as tar:
            for f in files:
                local_path = os.path.join(LOCAL_REPO_ROOT, f)
                if os.path.exists(local_path):
                    tar.add(local_path, arcname=f)
        
        size_mb = os.path.getsize(temp_tar) / 1024 / 1024
        print(f"  OK: Packaged {len(files)} files into {size_mb:.2f} MB archive.")
        
        # SCP the single archive to server
        remote_tar = f"{REMOTE_BASE}/sync_package.tar.gz"
        print("  Uploading archive to server...")
        result = subprocess.run(['scp', '-P', PORT, temp_tar, f'{SERVER}:{remote_tar}'], capture_output=True, text=True)
        if result.returncode != 0:
            print(f"  [FAIL] Failed to upload archive: {result.stderr.strip()}")
            return
            
        # Extract the archive on the server and delete the remote tar file
        print("  Extracting archive on server...")
        extract_cmd = f"tar -xzf {remote_tar} -C {REMOTE_BASE} --strip-components=1 && rm {remote_tar}"
        result = subprocess.run(['ssh', '-p', PORT, SERVER, extract_cmd], capture_output=True, text=True)
        if result.returncode == 0:
            print("  [OK] Extraction successful. Push complete.")
        else:
            print(f"  [FAIL] Failed to extract archive on server: {result.stderr.strip()}")
    except Exception as e:
        print(f"  [FAIL] Push sync encountered error: {e}")
    finally:
        if os.path.exists(temp_tar):
            os.remove(temp_tar)

def pull():
    """Download server code to local using a single compressed archive."""
    files = get_sync_files()
    print(f'Pulling {len(files)} files from server using compressed archive...')
    
    import tarfile
    import tempfile
    
    # Create a temporary tar file path locally
    fd, temp_tar = tempfile.mkstemp(suffix=".tar.gz")
    os.close(fd)
    
    remote_tar = f"{REMOTE_BASE}/sync_package.tar.gz"
    
    try:
        # Create tar file on the server. Since we want to archive specific files, we can pass them via stdin to tar
        print("  Creating archive on server...")
        # Get list of relative remote files (replace 'quant/' prefix)
        remote_paths = [f.replace('quant/', '', 1) for f in files]
        file_list_str = "\n".join(remote_paths)
        
        # Send file list and create tar on the server
        create_cmd = f"tar -czf {remote_tar} -C {REMOTE_BASE} -T -"
        result = subprocess.run(['ssh', '-p', PORT, SERVER, create_cmd], input=file_list_str, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"  [FAIL] Failed to create archive on server: {result.stderr.strip()}")
            return
            
        # SCP the archive to local machine
        print("  Downloading archive from server...")
        result = subprocess.run(['scp', '-P', PORT, f'{SERVER}:{remote_tar}', temp_tar], capture_output=True, text=True)
        if result.returncode != 0:
            print(f"  [FAIL] Failed to download archive: {result.stderr.strip()}")
            return
            
        # Delete remote archive
        subprocess.run(['ssh', '-p', PORT, SERVER, f'rm {remote_tar}'], capture_output=True)
        
        # Extract archive locally into LOCAL_REPO_ROOT
        print("  Extracting archive locally...")
        with tarfile.open(temp_tar, "r:gz") as tar:
            tar.extractall(path=LOCAL_REPO_ROOT)
            
        print("  [OK] Extraction successful. Pull complete.")
    except Exception as e:
        print(f"  [FAIL] Pull sync encountered error: {e}")
    finally:
        if os.path.exists(temp_tar):
            os.remove(temp_tar)

def status():
    """Show sync status."""
    files = get_sync_files()
    print(f'Dynamic Sync Status ({len(files)} files found):')
    for f in files:
        local_path = os.path.join(LOCAL_REPO_ROOT, f)
        exists = '[OK]' if os.path.exists(local_path) else '[--]'
        print(f'  {exists} {f}')

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print('Usage: python sync.py [push|pull|status]')
        sys.argv = ['sync.py', 'status']

    cmd = sys.argv[1]
    if cmd == 'push':
        push()
    elif cmd == 'pull':
        pull()
    elif cmd == 'status':
        status()
    else:
        print(f'Unknown command: {cmd}')
