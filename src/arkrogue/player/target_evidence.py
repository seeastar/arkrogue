"""Summarize a validated, session/instance-scoped window, not a full battle log."""


def explain_target(page):
    """Never turn a sampled HP delta, an exit, or a nearby hit into a cause.

    Scoped settlements and death links may be emitted by an adapter only if
    these are supported by original settlement evidence. The public Player
    currently supplies intervals, not a direct per-hit or death source.
    """
    caps = page["evidence_coverage"]
    uid, start, end = (
        page["instance_uid"],
        page["start_frame"],
        page["last_sampled_frame"],
    )
    if end < start:
        raise ValueError("Target clock reset")
    previous, previous_frame = None, start
    hits, death = {}, None
    truncated = page["history_evicted"]
    for row in page["history"]:
        sequence, frame = row["sequence"], row["frame"]
        if previous is None and not truncated and sequence != 1:
            raise ValueError("Missing start of target history")
        if previous is not None and sequence != previous + 1:
            raise ValueError("Discontinuous target history")
        if not previous_frame <= frame <= end or (
            "from_frame" in row and not start <= row["from_frame"] <= frame
        ):
            raise ValueError("Target evidence outside observation window")
        previous, previous_frame = sequence, frame
        if row["event"] == "damage_settled":
            if (
                row["evidence"] != "direct"
                or not caps["settled_hits"]
                or row["target_uid"] != uid
            ):
                raise ValueError("Damage lacks a target-scoped settlement source")
            hits[sequence] = row
        elif row["event"] == "unit_died":
            if (
                row["evidence"] != "direct"
                or not caps["death_causes"]
                or row["target_uid"] != uid
            ):
                raise ValueError("Death lacks a target-scoped source")
            linked = row["damage_sequence"]
            if linked is not None and (linked >= sequence or row["cause"] != "damage"):
                raise ValueError("Invalid causal reference")
            hit = hits.get(linked)
            if hit is not None and hit["hp_loss"] <= 0:
                raise ValueError("Fully absorbed damage cannot explain HP loss")
            # With eviction or capture gaps the referenced hit need not be in
            # this window. Never fill the hole with the most recent hit.
            if (
                linked is not None
                and hit is None
                and not (truncated or page["coverage_gap"])
            ):
                raise ValueError("Referenced settlement missing from complete window")
            death = {
                "frame": frame,
                "cause": row["cause"],
                "damage_sequence": hit["sequence"] if hit is not None else None,
                "source_uid": hit["source_uid"] if hit is not None else None,
                "evidence_missing": linked is not None and hit is None,
            }
    return {
        "scope": "retained_target_window",
        "settled_hits": list(hits.values()) if caps["settled_hits"] else None,
        "last_confirmed_death": death,
        "cause_source_available": caps["death_causes"],
        "window_incomplete": truncated or page["coverage_gap"],
    }
