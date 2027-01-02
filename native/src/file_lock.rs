#[cfg(test)]
mod tests {
    use crate::actions::Journal;
    use std::{
        fs,
        process::Command,
        sync::atomic::{AtomicBool, Ordering},
        thread,
    };

    #[test]
    fn a_journal_reopens_while_other_threads_start_programs() {
        let dir = std::env::temp_dir().join(format!("hoi4-live-reopen-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let path = dir.join("journal.jsonl");
        let done = AtomicBool::new(false);
        let busy = thread::scope(|scope| {
            for _ in 0..4 {
                scope.spawn(|| {
                    while !done.load(Ordering::Relaxed) {
                        Command::new("/usr/bin/true").status().unwrap();
                    }
                });
            }
            let busy = (0..2000)
                .filter(|_| {
                    drop(Journal::open(&path));
                    Journal::open(&path).is_err()
                })
                .count();
            done.store(true, Ordering::Relaxed);
            busy
        });
        fs::remove_dir_all(&dir).unwrap();
        assert_eq!(busy, 0, "reopens refused");
    }
}
