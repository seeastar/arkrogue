"""Read grade-zero development tables for explicitly requested themes."""


def extensions(topic, topic_id):
    detail = topic["details"][topic_id]
    key = {"rogue_1": "rl01", "rogue_2": "rl02", "rogue_3": "rl03", "rogue_4": "rl04"}[
        topic_id
    ]
    data = topic["customizeData"][key]
    if key == "rl04":
        data = data["commonDevelopment"]
    nodes = data["developments"]
    if not nodes:
        raise ValueError(f"{topic_id} 缺少成长节点")
    for node_id, node in nodes.items():
        if (
            node["buffId"] != node_id
            or not set(node["frontNodeId"] or []) <= nodes.keys()
        ):
            raise ValueError(f"成长节点编号或前置引用无效：{node_id}")
    return {
        "exploration": {
            "developments": nodes,
            "need_all_front": detail["detailConst"]["needAllFrontNode"],
        }
    }
