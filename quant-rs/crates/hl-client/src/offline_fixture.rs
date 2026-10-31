//! Loopback-only test transport, excluded from default release builds.
use serde_json::Value;
use std::io::{Read, Write};
use std::net::TcpListener;
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc, Mutex,
};
use std::time::Duration;

pub struct HttpFixture {
    pub url: String,
    pub requests: Arc<Mutex<Vec<Value>>>,
    done: Arc<AtomicBool>,
    worker: Option<std::thread::JoinHandle<()>>,
}
impl HttpFixture {
    pub fn new(handler: impl Fn(&Value) -> (u16, Value) + Send + 'static) -> Self {
        let listener = TcpListener::bind("127.0.0.1:0").expect("loopback bind");
        let url = format!("http://{}", listener.local_addr().unwrap());
        listener.set_nonblocking(true).unwrap();
        let requests = Arc::new(Mutex::new(Vec::new()));
        let seen = requests.clone();
        let done = Arc::new(AtomicBool::new(false));
        let stopped = done.clone();
        let worker = std::thread::spawn(move || {
            while !stopped.load(Ordering::Relaxed) {
                let (mut socket, _) = match listener.accept() {
                    Ok(value) => value,
                    Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                        std::thread::sleep(Duration::from_millis(1));
                        continue;
                    }
                    Err(_) => break,
                };
                socket
                    .set_read_timeout(Some(Duration::from_secs(2)))
                    .unwrap();
                let mut buffer = Vec::new();
                let mut chunk = [0u8; 4096];
                let request = (|| -> Option<Value> {
                    let (header_end, length) = loop {
                        let n = socket.read(&mut chunk).ok()?;
                        if n == 0 {
                            return None;
                        }
                        buffer.extend_from_slice(&chunk[..n]);
                        if buffer.len() > 1_000_000 {
                            return None;
                        }
                        if let Some(pos) = buffer.windows(4).position(|x| x == b"\r\n\r\n") {
                            let headers = std::str::from_utf8(&buffer[..pos]).ok()?;
                            let length = headers.lines().find_map(|line| {
                                let (key, value) = line.split_once(':')?;
                                key.eq_ignore_ascii_case("content-length")
                                    .then(|| value.trim().parse::<usize>().ok())
                                    .flatten()
                            })?;
                            break (pos + 4, length);
                        }
                    };
                    while buffer.len() < header_end + length {
                        let n = socket.read(&mut chunk).ok()?;
                        if n == 0 {
                            return None;
                        }
                        buffer.extend_from_slice(&chunk[..n]);
                    }
                    serde_json::from_slice(&buffer[header_end..header_end + length]).ok()
                })();
                if let Some(request) = request {
                    seen.lock().unwrap().push(request.clone());
                    let (status, body) = handler(&request);
                    let body = body.to_string();
                    let response=format!("HTTP/1.1 {status} OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",body.len());
                    let _ = socket.write_all(response.as_bytes());
                }
            }
        });
        Self {
            url,
            requests,
            done,
            worker: Some(worker),
        }
    }
}
impl Drop for HttpFixture {
    fn drop(&mut self) {
        self.done.store(true, Ordering::Relaxed);
        if let Some(worker) = self.worker.take() {
            let _ = worker.join();
        }
    }
}
