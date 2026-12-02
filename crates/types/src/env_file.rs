//! where the secrets live. since 2026-12-01 the canonical file is
//! `~/.config/galactic_trading_firm/env` (dir 700, file 600), outside the repo. `GTF_ENV_FILE`
//! overrides the path; a clone that has not been migrated falls back to `<cwd>/.env` (and its
//! parents, dotenvy's default) so nothing breaks before the file is moved. the systemd units load the
//! same file through `EnvironmentFile=`; the shell scripts through `scripts/lib/env.sh`; the python
//! tools (`scripts/pipeline/db.py`, `scripts/lab/lab.py`) resolve it with the same three steps.
//! values already in the process environment always win (dotenvy never overrides).

use std::path::PathBuf;

/// the file the tools look for first.
pub const DEFAULT_RELATIVE_TO_HOME: &str = ".config/galactic_trading_firm/env";

/// the resolved path: `$GTF_ENV_FILE`, else `$HOME/.config/galactic_trading_firm/env`. `None` only
/// when neither variable is set.
pub fn env_file_path() -> Option<PathBuf> {
    if let Ok(p) = std::env::var("GTF_ENV_FILE") {
        if !p.is_empty() {
            return Some(PathBuf::from(p));
        }
    }
    std::env::var("HOME").ok().map(|h| PathBuf::from(h).join(DEFAULT_RELATIVE_TO_HOME))
}

/// load the secrets into the process environment: the resolved file if it exists, else dotenvy's
/// `.env` search from the cwd. returns the file that was loaded, if any. never prints a value.
pub fn load_env_file() -> Option<PathBuf> {
    if let Some(p) = env_file_path() {
        if p.is_file() {
            return dotenvy::from_path(&p).ok().map(|_| p);
        }
    }
    dotenvy::dotenv().ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn override_wins_then_home() {
        // env mutation is process-wide: keep this the only test that touches GTF_ENV_FILE
        std::env::set_var("GTF_ENV_FILE", "/tmp/gtf-test-env");
        assert_eq!(env_file_path(), Some(PathBuf::from("/tmp/gtf-test-env")));
        std::env::set_var("GTF_ENV_FILE", "");
        let p = env_file_path().expect("HOME is set in tests");
        assert!(p.ends_with(DEFAULT_RELATIVE_TO_HOME), "{p:?}");
        std::env::remove_var("GTF_ENV_FILE");
    }
}
