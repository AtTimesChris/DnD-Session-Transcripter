"""v2.82 (N170): Audio settings a campaign can keep for itself (Qt-free): the table, the language and how Whisper is
guided differ per campaign; the model, the devices and levelling belong to this PC and stay shared. Kept as JSON in
app_metadata, so there is no new database column. A campaign without its own settings uses the shared ones."""
import json

CAMPAIGN_KEY = "campaign_settings|{}"
KEYS = ("whisper_language", "diarization_min_speakers", "use_campaign_context", "whisper_style_hint", "whisper_use_hotwords",
        "voiceprints_share_across_campaigns", "diarization_short_unknown_seconds", "whisper_vad_threshold",
        "match_voices_after_identify", "missed_speech_after_identify", "readings_after_identify")


def own_settings(db, campaign_id):
    """What this campaign keeps for itself, {} when it uses the shared settings."""
    if db is None or not campaign_id or not hasattr(db, "meta_get"):
        return {}
    try:
        saved = json.loads(db.meta_get(CAMPAIGN_KEY.format(campaign_id)) or "{}")
    except (ValueError, TypeError):
        return {}
    return {k: v for k, v in saved.items() if k in KEYS} if isinstance(saved, dict) else {}


def settings_for(config, db, campaign_id):
    """The settings to run with: the shared ones, with the campaign's own on top. A copy: config is never changed."""
    return {**config, **own_settings(db, campaign_id)}


def save_settings(config, db, campaign_id, values, campaign_only):
    """Keep what the Audio settings window holds. campaign_only: the KEYS go to the campaign and the shared ones stay
    as they were; otherwise all are shared and the campaign has none of its own. Changes config; the caller saves it."""
    if campaign_only and campaign_id:
        db.meta_set(CAMPAIGN_KEY.format(campaign_id), json.dumps({k: values[k] for k in KEYS if k in values}))
        config.update({k: v for k, v in values.items() if k not in KEYS})
        return
    if campaign_id and own_settings(db, campaign_id):
        db.meta_set(CAMPAIGN_KEY.format(campaign_id), "")
    config.update(values)
