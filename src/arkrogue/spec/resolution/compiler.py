"""Build a frozen battle input and the state consumed by every preview."""

import json
from arkrogue.spec.battle_configuration import ConfigurationError, digest, FROZEN_SCHEMA


from arkrogue.spec.topics.registry import LEGACY_TOPIC_ID, get_topic


def default_topic_options(topic_id):
    return get_topic(topic_id).default_topic_options()


def expand_configuration(
    configuration, catalog, *, stage_details=None, allow_unknown_zone_visits=False
):
    rules = get_topic(
        configuration.get("topic_id", catalog.data.get("topic_id", LEGACY_TOPIC_ID))
    )
    expanded, issues, projection = rules.expand(
        configuration,
        catalog,
        stage_details=stage_details,
        allow_unknown_zone_visits=allow_unknown_zone_visits,
    )
    expanded["roguelike"]["topic_id"] = rules.ID
    return expanded, issues, projection


def compile_configuration(
    configuration,
    catalog,
    *,
    config_sha256=None,
    stage_details=None,
    allow_unknown_zone_visits=False,
):
    if config_sha256 is None:
        config_sha256 = digest(
            json.dumps(
                configuration, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
        )
    expanded, issues, projection = expand_configuration(
        configuration,
        catalog,
        stage_details=stage_details,
        allow_unknown_zone_visits=allow_unknown_zone_visits,
    )
    if issues:
        raise ConfigurationError(
            "不能冻结战斗输入；" + "；".join(issues), issues=issues, path="/topic"
        )
    snapshot = {
        "schema": FROZEN_SCHEMA,
        "material_version": catalog.data["material_version"],
        "config_sha256": config_sha256,
        "catalog_sha256": catalog.sha256,
        "source_manifest_sha256": catalog.data["sources"]["manifest"]["sha256"],
        **expanded,
    }

    from arkrogue.core.contracts import validate

    validate(
        "player/battle-input.schema.json", snapshot, code="configuration.output_invalid"
    )
    return snapshot, projection
