TAG_RELATIONS = {
    "implementation": {
        "related": ["greedy", "brute force", "constructive algorithms"],
        "prerequisite": []
    },
    "greedy": {
        "related": ["implementation", "sortings", "constructive algorithms", "two pointers"],
        "prerequisite": ["implementation"]
    },
    "sortings": {
        "related": ["binary search", "greedy", "two pointers"],
        "prerequisite": ["implementation"]
    },
    "binary search": {
        "related": ["sortings", "two pointers", "greedy"],
        "prerequisite": ["implementation", "sortings"]
    },
    "two pointers": {
        "related": ["sortings", "binary search", "greedy"],
        "prerequisite": ["implementation"]
    },
    "dp": {
        "related": ["bitmasks", "trees", "combinatorics", "greedy"],
        "prerequisite": ["brute force", "implementation"]
    },
    "bitmasks": {
        "related": ["dp", "brute force", "combinatorics"],
        "prerequisite": ["implementation"]
    },
    "graphs": {
        "related": ["dfs and similar", "trees", "shortest paths", "dsu"],
        "prerequisite": ["dfs and similar"]
    },
    "dfs and similar": {
        "related": ["graphs", "trees", "dsu"],
        "prerequisite": ["implementation"]
    },
    "trees": {
        "related": ["graphs", "dfs and similar", "dp", "data structures"],
        "prerequisite": ["dfs and similar"]
    },
    "shortest paths": {
        "related": ["graphs", "dfs and similar"],
        "prerequisite": ["graphs"]
    },
    "dsu": {
        "related": ["graphs", "data structures"],
        "prerequisite": ["implementation"]
    },
    "data structures": {
        "related": ["trees", "dsu", "two pointers", "divide and conquer"],
        "prerequisite": ["implementation"]
    },
    "math": {
        "related": ["number theory", "combinatorics", "probabilities", "geometry"],
        "prerequisite": ["implementation"]
    },
    "number theory": {
        "related": ["math", "combinatorics"],
        "prerequisite": ["math"]
    },
    "combinatorics": {
        "related": ["math", "dp", "probabilities"],
        "prerequisite": ["math"]
    },
    "strings": {
        "related": ["hashing", "string suffix structures", "data structures"],
        "prerequisite": ["implementation"]
    },
    "hashing": {
        "related": ["strings", "data structures"],
        "prerequisite": ["strings"]
    }
}


def normalize_tag(tag):
    return str(tag).strip().lower()


def expand_tags(tags):
    original = {normalize_tag(tag) for tag in tags if str(tag).strip()}
    related = set()
    prerequisite = set()
    for tag in original:
        info = TAG_RELATIONS.get(tag, {})
        related.update(normalize_tag(x) for x in info.get("related", []))
        prerequisite.update(normalize_tag(x) for x in info.get("prerequisite", []))
    return {
        "original": original,
        "related": related - original,
        "prerequisite": prerequisite - original,
        "all": original | related | prerequisite
    }


def kg_match_score(problem_tags, user_tags):
    expanded = expand_tags(user_tags)
    if not problem_tags:
        return 0.0
    score = 0.0
    for tag in problem_tags:
        key = normalize_tag(tag)
        if key in expanded["original"]:
            score += 1.0
        elif key in expanded["related"]:
            score += 0.6
        elif key in expanded["prerequisite"]:
            score += 0.4
    return score / len(problem_tags)


def get_expanded_tag_set(tags):
    return expand_tags(tags)["all"]