//! T-OBS-23 (2026-10-06): 引擎日志时间戳注入
//!
//! ## 为什么需要
//!
//! `trading.log` 此前所有日志行**无时间前缀**: systemd 单元用
//! `StandardOutput=append:...` 直写 (该模式本身不加时间戳), 引擎 129 处
//! `println!`/`eprintln!` 也只写裸文本。后果是事中归因只能靠 Heartbeat 30s
//! 一拍夹逼出粗区间 —— 2026-10-06 复盘 "选股打满 HL 额度连累引擎 429" 时,
//! 17 条 429 只能定位到 `12:15:02~12:16:04` 一个窗口, 62 秒里约 30 秒无法
//! 归因; `trading.log.1` 的 77 条 429 / 112 条 WARN 至今无法归因到具体日期。
//!
//! ## 为什么不用另外两条路
//!
//!   ① systemd 换 `StandardOutput=pipe:awk ...` — 会与现有 `logrotate`
//!      `copytruncate` 打架 (管道持旧 fd, truncate 后写入偏移不回零 → 文件
//!      出现 NUL 空洞, `grep -c` 行数会算错), 且 `systemctl status` 失去日志,
//!      且改 unit 文件属生产写入需逐次授权。
//!   ② 在 `main` 里替换进程 stdout — Rust `std` 不暴露该替换点 (已试过并删除)。
//!
//! 故采用 ③: 两个宏 + 调用点机械替换。
//!
//! ## 兼容性 (2026-10-06 只读核查, 非推断)
//!
//! 引用 `trading.log` 的三个脚本**全部是全文包含匹配, 无一行首锚定**:
//!   - `quant/scripts/healthcheck.py:203` — `'CRITICAL' in line or 'Traceback' in line`
//!   - `quant/scripts/deploy_rust_binary.py:369` — 仅 `splitlines()` 后打印, 不匹配
//!   - `quant/scripts/deploy.py:504` — 仅是人眼阅读的建议文案
//!
//! 故加行首前缀不破坏任何现有解析。前缀 `YYYY-MM-DD HH:MM:SS ` 与 `AGENTS.md`
//! §5 系统量化不变量第 1 条 (全系统时间戳 UTC) 一致。

/// 打一行带 UTC 秒级时间戳的文本到 stdout (语义同 `println!`)。
///
/// ```ignore
/// ts_println!("[Gate] state = {}", state);
/// // => 2026-10-06 12:15:02 [Gate] state = ON
/// ```
macro_rules! ts_println {
    ($($arg:tt)*) => {{
        let ts = chrono::Utc::now().format("%Y-%m-%d %H:%M:%S");
        let mut h = std::io::stdout().lock();
        let _ = std::io::Write::write_fmt(
            &mut h,
            format_args!("{} {}\n", ts, format_args!($($arg)*)),
        );
    }};
}

/// 打一行带 UTC 秒级时间戳的文本到 stderr (语义同 `eprintln!`)。
macro_rules! ts_eprintln {
    ($($arg:tt)*) => {{
        let ts = chrono::Utc::now().format("%Y-%m-%d %H:%M:%S");
        let mut h = std::io::stderr().lock();
        let _ = std::io::Write::write_fmt(
            &mut h,
            format_args!("{} {}\n", ts, format_args!($($arg)*)),
        );
    }};
}

// crate 内重新导出, 使 `use crate::tslog::{ts_println, ts_eprintln};` 可用。
// 不用 `#[macro_export]`: 那会把宏提升到 crate 根, 与本 crate 的模块组织不符。
pub(crate) use ts_eprintln;
pub(crate) use ts_println;
