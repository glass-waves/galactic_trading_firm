use std::fmt;

use tracing::warn;
use types::config::ConfigWarning;
use types::StrategyConfig;

#[derive(Debug)]
pub enum ConfigError {
    NotFound,
    RowNotFound(i64),
    DatabaseError(sqlx::Error),
    DeserializationError(serde_json::Error),
    ValidationError(String),
}

impl fmt::Display for ConfigError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ConfigError::NotFound => write!(f, "no promoted config found"),
            ConfigError::RowNotFound(id) => write!(f, "config_versions row {id} not found"),
            ConfigError::DatabaseError(e) => write!(f, "database error: {e}"),
            ConfigError::DeserializationError(e) => write!(f, "config deserialization error: {e}"),
            ConfigError::ValidationError(msg) => write!(f, "config validation error: {msg}"),
        }
    }
}

impl From<sqlx::Error> for ConfigError {
    fn from(e: sqlx::Error) -> Self {
        ConfigError::DatabaseError(e)
    }
}

impl From<serde_json::Error> for ConfigError {
    fn from(e: serde_json::Error) -> Self {
        ConfigError::DeserializationError(e)
    }
}

/// load the latest promoted config. returns the `config_versions.id` row id
/// alongside the parsed blob — callers must use the row id (not the blob's
/// `config_id`) for trade attribution and hot-reload tracking.
pub async fn load_config(pool: &sqlx::PgPool) -> Result<(i64, StrategyConfig), ConfigError> {
    let row: Option<(i64, serde_json::Value)> = sqlx::query_as(
        "SELECT id, config_blob FROM config_versions WHERE status = 'promoted' \
         ORDER BY promoted_at DESC NULLS LAST, id DESC LIMIT 1",
    )
    .fetch_optional(pool)
    .await?;

    let (row_id, config_blob) = row.ok_or(ConfigError::NotFound)?;
    let config = parse_and_validate(config_blob)?;
    log_config_warnings(row_id, &config);
    Ok((row_id, config))
}

/// load one specific `config_versions` row by id, whatever its status (shadow books
/// run rows that are `validated` / `backtesting`, never promoted).
pub async fn load_config_by_id(
    pool: &sqlx::PgPool,
    id: i64,
) -> Result<(i64, StrategyConfig), ConfigError> {
    let row: Option<(i64, serde_json::Value)> =
        sqlx::query_as("SELECT id, config_blob FROM config_versions WHERE id = $1")
            .bind(id)
            .fetch_optional(pool)
            .await?;
    let (row_id, config_blob) = row.ok_or(ConfigError::RowNotFound(id))?;
    let config = parse_and_validate(config_blob)?;
    log_config_warnings(row_id, &config);
    Ok((row_id, config))
}

/// `warn!` once per `types::config::validate` rule hit (inert or unreachable knobs) and
/// return them, so a caller can forward the list (e.g. one ntfy line per start).
pub fn log_config_warnings(row_id: i64, config: &StrategyConfig) -> Vec<ConfigWarning> {
    let warnings = types::config::validate(config);
    for w in &warnings {
        warn!(config_row = row_id, rule = w.rule, "config warning: {}", w.message);
    }
    warnings
}

fn parse_and_validate(config_blob: serde_json::Value) -> Result<StrategyConfig, ConfigError> {
    let config: StrategyConfig = serde_json::from_value(config_blob)?;
    if config.indicators.is_empty() {
        return Err(ConfigError::ValidationError(
            "config must have at least one indicator".to_string(),
        ));
    }
    if config.actions.is_empty() {
        return Err(ConfigError::ValidationError(
            "config must have at least one action".to_string(),
        ));
    }
    Ok(config)
}
