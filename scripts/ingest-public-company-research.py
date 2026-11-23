"""Run the bounded, seed-only company research authorized for this workspace."""

import argparse
import asyncio
import hashlib
import json
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from agents.buyer_discovery.storage import connection, database_path, duplicates, now, save_lead
from agents.supplier_discovery.safety import permitted_page

BUYER_CATEGORY = "Verified public company / Potential packaging consumer"
SUPPLIER_EVENT = "Public supplier evidence recorded"
ACTOR = "authorized-public-research"
BUYERS = (
    ("Innovative Biscuits", "https://innovativebiscuits.com/", "Biscuit manufacturing",
     ("Innovative Biscuits", "Lahore", "Pakistan", "Digestive", "Butter Crunch"),
     "The company site lists biscuit ranges including Digestive and Butter Crunch and gives a Lahore, Pakistan business address."),
    ("Mayfair Pakistan / Asian Food Industries Limited", "https://mayfairfood.com/pk/brand/",
     "Food manufacturing",
     ("Mayfair", "Asian Food Industries Limited", "Lahore", "Pakistan", "Confectionery", "Biscuits", "Manufacturing"),
     "The site identifies Asian Food Industries Limited at a Lahore, Pakistan address and lists confectionery, biscuits and baked products."),
    ("Nestlé Pakistan", "https://www.nestle.pk/ask-nestle/company", "Food and beverage manufacturing",
     ("Nestlé Pakistan", "Lahore", "production facilities", "Sheikhupura", "Kabirwala"),
     "The company reports a Lahore headquarters and production facilities in Pakistan, including multiproduct factories in Sheikhupura and Kabirwala."),
)
SUPPLIER = (
    ("https://packagesconvertors.com.pk/company-profile/",
     ("Packages Convertors Limited", "manufacturing concern", "packaging materials", "Lahore"),
     "The company profile identifies Packages Convertors Limited as a Lahore-based manufacturer of packaging materials and tissue products.",
     "Verified public company"),
    ("https://packagesconvertors.com.pk/packaging/", ("RTI Carton", "Folding Cartons"),
     "The packaging page lists RTI Carton within its folding-carton product family.",
     "Verified public product family"),
)


async def collect(url, terms, summary, category, allowed, robots):
    html, final = await permitted_page(url, allowed, robots)
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    body = unicodedata.normalize("NFKC", " ".join(soup.get_text(" ", strip=True).split())).casefold()
    missing = [term for term in terms if term.casefold() not in body]
    if missing:
        raise ValueError("Page lacks expected evidence: " + ", ".join(missing))
    return {
        "url": url, "retrieved_url": final, "retrieved_at": now(),
        "source_identity": urlsplit(final).hostname, "classification": category,
        "summary": summary, "verified_terms": terms,
        "html_sha256": hashlib.sha256(html.encode()).hexdigest(),
    }


def record_buyers(conn, results, started):
    staged = []
    decisions = []
    for company, url, industry, evidence, failure in results:
        decision = {"company": company, "url": url}
        decisions.append(decision)
        if failure:
            decision.update(decision="Excluded", reason=failure)
            continue
        parsed = urlsplit(url)
        data = {
            "company": company, "website": f"{parsed.scheme}://{parsed.netloc}/",
            "city": "Lahore", "country": "Pakistan", "industry": industry,
            "buyer_type": BUYER_CATEGORY, "relevance": evidence["summary"],
            "missing_information": ["Purchasing demand", "Authorized RFQ", "Packaging specifications"],
        }
        matches = duplicates(conn, data)
        if matches or conn.execute("SELECT 1 FROM buyer_discovery_sources WHERE source_key=? OR url=?",
                                   ("public:" + url, url)).fetchone():
            decision.update(decision="Previously recorded identity or source", duplicate_warning=True)
            continue
        staged.append((data, evidence))
        decision.update(decision="Pending Review", reason=evidence["summary"])
    if not staged:
        return {"job": None, "candidates": [], "decisions": decisions}
    finished = now()
    status = "Completed with warnings" if any(r[4] for r in results) else "Completed"
    duplicate_count = sum(bool(d.get("duplicate_warning")) for d in decisions)
    job = conn.execute(
        """INSERT INTO buyer_discovery_jobs
        (trigger_type,actor,status,stage,filters,created_at,finished_at,found,duplicates,failed)
        VALUES(?,?,?,?,?,?,?,?,?,?)""",
        ("Public sources", ACTOR, status, status, json.dumps({
            "industry": "Food manufacturing", "city": "Lahore",
            "seed_urls": [r[1] for r in results], "mode": "seeds",
        }), started, finished, len(staged), duplicate_count, sum(bool(r[4]) for r in results)),
    ).lastrowid
    candidates = []
    for data, evidence in staged:
        lead, _ = save_lead(conn, data, "public:" + evidence["url"], BUYER_CATEGORY,
                            [evidence], job, source_url=evidence["url"], accessed_at=evidence["retrieved_at"],
                            actor=ACTOR)
        source = conn.execute("SELECT id FROM buyer_discovery_sources WHERE lead_id=?", (lead,)).fetchone()[0]
        candidates.append({"lead": lead, "source": source, "company": data["company"]})
    report = {
        "provider": "Official source pages", "provider_requests": 0,
        "started_at": started, "finished_at": finished, "pages_attempted": len(results),
        "pages_retrieved": sum(bool(r[3]) for r in results), "decisions": decisions,
        "ai": {"status": "Disabled"},
    }
    conn.execute("INSERT INTO buyer_discovery_job_reports(job_id,payload) VALUES(?,?)",
                 (job, json.dumps(report)))
    return {"job": job, "candidates": candidates, "decisions": decisions}


def record_supplier(conn, evidence, started, errors):
    vendor = conn.execute("SELECT legal_name, website FROM vendors WHERE id=6").fetchone()
    if not vendor or vendor["legal_name"] != "Packages Convertors Limited" or (
        urlsplit(vendor["website"]).hostname != "packagesconvertors.com.pk"
    ):
        raise ValueError("Vendor #6 identity does not match the verified sources")
    catalog = conn.execute("""SELECT id, name FROM catalog_jobs WHERE vendor_id=6 AND id=?""",
                           ("c0fd14cd52374779ab4c67a8c81d2252",)).fetchone()
    if not catalog:
        raise ValueError("The referenced supplier workbook is missing")
    row = conn.execute(
        "SELECT id,ordinal,source FROM catalog_rows WHERE job_id=? AND raw LIKE '%P032%'",
        (catalog["id"],),
    ).fetchall()
    if len(row) != 1:
        raise ValueError("Could not identify the original P032 workbook row uniquely")
    fresh = [
        item for item in evidence if not conn.execute(
            """SELECT 1 FROM discovery_activity
            WHERE action=? AND json_valid(detail) AND json_extract(detail,'$.vendor_id')=6
            AND json_extract(detail,'$.url')=?""", (SUPPLIER_EVENT, item["url"]),
        ).fetchone()
    ]
    if not fresh:
        return {"job": None, "evidence": [], "errors": errors}
    stamp = now()
    job = conn.execute(
        """INSERT INTO discovery_jobs
        (trigger_type,actor,status,stage,filters,created_at,finished_at,failed)
        VALUES(?,?,?,?,?,?,?,?)""",
        ("Public sources", ACTOR, "Completed with warnings" if errors else "Completed",
         "Existing vendor evidence", json.dumps({"vendor_id": 6, "seed_urls": [e["url"] for e in evidence]}),
         started, stamp, len(errors)),
    ).lastrowid
    ids = []
    for item in fresh:
        detail = {**item, "vendor_id": 6, "company": vendor["legal_name"]}
        if item["classification"] == "Verified public product family":
            detail.update(catalog_job_id=catalog["id"], workbook=catalog["name"],
                          catalog_row=dict(row[0]), workbook_reference="P032", product_family="RTI Carton",
                          missing_fields=["Exact SKU", "Quote", "Availability and quantity", "MOQ",
                                          "Dimensions", "GSM", "Delivery terms"])
        ids.append(conn.execute(
            "INSERT INTO discovery_activity(job_id,actor,action,detail,at) VALUES(?,?,?,?,?)",
            (job, ACTOR, SUPPLIER_EVENT, json.dumps(detail), stamp),
        ).lastrowid)
    return {"job": job, "evidence": ids, "errors": errors}


async def run():
    allowed = {"innovativebiscuits.com", "mayfairfood.com", "nestle.pk", "packagesconvertors.com.pk"}
    robots = {}
    started = now()
    buyers = []
    supplier = []
    supplier_errors = []
    for company, url, industry, terms, summary in BUYERS:
        try:
            evidence = await collect(url, terms, summary, BUYER_CATEGORY, allowed, robots)
            buyers.append((company, url, industry, evidence, None))
        except (OSError, ValueError) as exc:
            buyers.append((company, url, industry, None, str(exc)))
    for url, terms, summary, category in SUPPLIER:
        try:
            supplier.append(await collect(url, terms, summary, category, allowed, robots))
        except (OSError, ValueError) as exc:
            supplier_errors.append({"url": url, "reason": str(exc)})
    if database_path().resolve() != ROOT / "frontend" / "data" / "trade.db":
        raise ValueError("The configured database is not the canonical database")
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        result = {"buyers": record_buyers(conn, buyers, started),
                  "supplier": record_supplier(conn, supplier, started, supplier_errors)}
    print(json.dumps(result, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", required=True,
                        help="Authorize the seed-only inserts after backing up the canonical database")
    parser.parse_args()
    asyncio.run(run())
