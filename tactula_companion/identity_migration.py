"""Authenticated one-way MQTT identity migration; persistent asset aliases."""
import re
import secrets


def migration_candidates(db, keys, active):
    """Probe only existing, fully paired legacy devices with no target record."""
    occupied = {r[0] for r in db.execute('SELECT id FROM devices UNION SELECT id FROM secure_keys')}
    paired = {r[0] for r in db.execute("SELECT id FROM secure_keys JOIN devices USING(id) WHERE state='paired'")}
    result = {}
    for old in keys:
        if old not in paired or not re.fullmatch(r'touchdeck_[0-9a-f]{6}', old):
            continue
        new = 'tactula_' + old.split('_', 1)[1]
        if new not in occupied and old not in active and new not in active:
            result[new] = old
    return result


def migrate_verified(db, old, new, expected_key, alive, active):
    """Call within the monitor transaction, only with verified heartbeat IDs."""
    if (not re.fullmatch(r'touchdeck_[0-9a-f]{6}', old)
            or new != 'tactula_' + old.split('_', 1)[1]
            or new not in alive or old in alive or old in active or new in active):
        return False
    row = db.execute("SELECT key FROM secure_keys JOIN devices USING(id) WHERE id=? AND state='paired'", (old,)).fetchone()
    if not row or not secrets.compare_digest(row[0], expected_key):
        return False
    if db.execute('SELECT 1 FROM devices WHERE id=? UNION SELECT 1 FROM secure_keys WHERE id=? UNION SELECT 1 FROM display_geometry WHERE id=? UNION SELECT 1 FROM device_identity_aliases WHERE id=? OR legacy_id=?', (new, new, new, new, old)).fetchone():
        return False
    # No DELETE: retain geometry and avoid the existing delete trigger.
    db.execute('UPDATE devices SET id=? WHERE id=?', (new, old))
    db.execute('UPDATE secure_keys SET id=? WHERE id=?', (new, old))
    db.execute('UPDATE display_geometry SET id=? WHERE id=?', (new, old))
    db.execute('INSERT INTO device_identity_aliases(id,legacy_id) VALUES (?,?)', (new, old))
    return True


def legacy_identity(db, device):
    row = db.execute('SELECT legacy_id FROM device_identity_aliases WHERE id=?', (device,)).fetchone()
    return row[0] if row else device
