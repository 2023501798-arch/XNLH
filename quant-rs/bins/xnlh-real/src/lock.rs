use anyhow::{anyhow, Result};
use std::fs::File;
use std::path::Path;

pub struct ProcessLock {
    _file: File,
}

impl ProcessLock {
    pub fn acquire(path: &Path) -> Result<Self> {
        let file = File::create(path)
            .map_err(|e| anyhow!("Failed to open lockfile {}: {}", path.display(), e))?;

        #[cfg(unix)]
        {
            use std::os::unix::io::AsRawFd;
            let fd = file.as_raw_fd();
            let ret = unsafe { libc::flock(fd, libc::LOCK_EX | libc::LOCK_NB) };
            if ret != 0 {
                return Err(anyhow!(
                    "Another instance of xnlh-real is already running! (flock failed on {})",
                    path.display()
                ));
            }
        }

        Ok(Self { _file: file })
    }
}
