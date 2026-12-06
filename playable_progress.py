"""Project the account's playable progress from server synchronization packets."""


def apply_playable_sync(completion, fields, started=None):
    if fields.get("all_sync"):
        completion.clear()
        if started is not None:
            started.clear()
    for play in fields.get("plays", ()):
        key = play.get("play_id")
        status = play.get("status")
        if key and status in (2, 3):
            completion[key] = True
        elif key and status == 1 and started is not None:
            started.add(key)
    for key in fields.get("finish_plays", ()):
        completion[key] = True
    for play in fields.get("finish", ()):
        if key := play.get("play_id"):
            completion[key] = True
    for key in fields.get("del_finish_plays", ()):
        completion[key] = False


def playable_snapshot(completion, started, full_sync):
    return {
        "kind": "packet",
        "direction": 2,
        "message_id": 9400,
        "type": "Protocal.Cs.PlayableSync",
        "playable_full_sync": full_sync,
        "fields": {
            "all_sync": True,
            "finish_plays": [key for key, complete in completion.items() if complete],
            "del_finish_plays": [key for key, complete in completion.items() if not complete],
            "plays": [{"play_id": key, "status": 1} for key in sorted(started)],
        },
    }
