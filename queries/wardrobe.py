from pathlib import Path


_SUMMARY_SQL_PATH = Path(__file__).with_name("wardrobe_summary.sql")

# Label for items whose category has no parent (a top-level category).
NO_SUBCATEGORY = "General"


def get_wardrobe_summary(connection, user_id):
    summary_sql = _SUMMARY_SQL_PATH.read_text(encoding="utf-8")
    with connection.cursor() as cursor:
        cursor.execute(summary_sql, (user_id,))
        columns = [column.name for column in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


def group_wardrobe_summary(rows):
    """Turn the flat Q-01 ROLLUP rows into a tree for the summary page.

    ROLLUP returns one row per level: the GROUPING() flags say which columns
    were rolled up. The detail rows (no flag set) become the brands, the
    subtotal rows give the totals of each subcategory and parent category,
    and the row with every flag set is the grand total. No numbers are added
    up here: every total comes from the database.

    Returns (grand_total, parents). Parents, their subcategories and brands
    are sorted by total value, highest first. Each level has a "share": its
    percentage of the level above it.
    """
    grand = {"item_count": 0, "total_price": 0}
    parents = {}

    def parent_node(name):
        return parents.setdefault(name, {
            "name": name, "item_count": 0, "total_price": 0, "subs": {},
        })

    def sub_node(parent, name):
        return parent["subs"].setdefault(name or NO_SUBCATEGORY, {
            "name": name or NO_SUBCATEGORY, "item_count": 0, "total_price": 0,
            "brands": [],
        })

    for row in rows:
        totals = {"item_count": row["item_count"], "total_price": row["total_price"]}
        if row["parent_cat_is_total"]:
            grand = totals
        elif row["sub_cat_is_total"]:
            parent_node(row["parent_cat"]).update(totals)
        elif row["brand_is_total"]:
            sub_node(parent_node(row["parent_cat"]), row["sub_cat"]).update(totals)
        else:
            sub_node(parent_node(row["parent_cat"]), row["sub_cat"])["brands"].append(
                {"name": row["brand_name"], **totals})

    def share(part, whole):
        return round(float(part) * 100 / float(whole), 1) if whole else 0.0

    def by_value(node):
        return (-node["total_price"], node["name"])

    result = []
    for parent in sorted(parents.values(), key=by_value):
        parent["share"] = share(parent["total_price"], grand["total_price"])
        subs = sorted(parent.pop("subs").values(), key=by_value)
        for sub in subs:
            sub["share"] = share(sub["total_price"], parent["total_price"])
            sub["brands"].sort(key=by_value)
            for brand in sub["brands"]:
                brand["share"] = share(brand["total_price"], sub["total_price"])
        parent["subs"] = subs
        result.append(parent)
    return grand, result
