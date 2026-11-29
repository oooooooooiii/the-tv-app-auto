import os
import sys
import json
import re
import time
from datetime import datetime, timezone, timedelta
import urllib.parse
import requests

FIREBASE_URL = os.getenv("FIREBASE_URL")
FIREBASE_SECRET = os.getenv("FIREBASE_SECRET")
SOURCE_API_URL = os.getenv("SOURCE_API_URL")

FIXED_DEMO_STREAM = "https://file.genoads.com/ch1.m3u8"
BACKUP_LOGO = "https://i.ibb.co/1Yh8PdLH/1000459066.jpg"

CATEGORY_SYNONYMS = {
    "american football": ["american football", "nfl", "cfb", "ncaaf", "ncaa football", "college football"],
    "soccer": ["soccer", "football", "efl", "epl", "premier league", "laliga", "la liga", "serie a", "bundesliga", "ligue 1", "ucl", "uel", "mls", "fifa", "uefa"],
    "basketball": ["basketball", "nba", "wnba", "euroleague", "ncaab", "ncaa men", "ncaa women", "ncaa basketball", "college basketball"],
    "hockey": ["hockey", "nhl"],
    "baseball": ["baseball", "mlb"],
    "racing": ["racing", "f1", "formula", "nascar", "cup series", "motogp"],
    "fighting": ["fighting", "boxing", "mma", "ufc", "wwe", "wrestling"]
}

def clean_text(text):
    if not text:
        return ""
    text = str(text).lower().strip()
    text = re.sub(r'\b(f\.?c\.?|c\.?f\.?|a\.?f\.?c\.?|s\.?c\.?)\b', ' ', text)
    text = re.sub(r'\butd\b', 'united', text)
    text = re.sub(r'\bath\b', 'athletic', text)
    text = re.sub(r'[\(\)\[\]\{\}\-–—_\.:;,/\\&]', ' ', text)
    tokens = text.split()
    stopwords = {"vs", "at", "the", "fc", "cf", "afc", "sc", "club", "team", "de"}
    meaningful = [w for w in tokens if w not in stopwords]
    return " ".join(meaningful)

def get_canonical_sport(cleaned_cat):
    if not cleaned_cat:
        return ""
    for main_cat, syns in CATEGORY_SYNONYMS.items():
        for s in syns:
            if re.search(r'\b' + re.escape(s) + r'\b', cleaned_cat):
                return main_cat
    return ""

def are_categories_matching(cat1, cat2):
    c1 = clean_text(cat1)
    c2 = clean_text(cat2)
    if not c1 or not c2 or c1 == "sports" or c2 == "sports":
        return True
    if c1 == c2:
        return True
    w1 = set(c1.split())
    w2 = set(c2.split())
    gender_tags = {"men", "women", "fem", "ladies"}
    if (w1 & gender_tags) and (w2 & gender_tags) and (w1 & gender_tags) != (w2 & gender_tags):
        return False
    s1 = get_canonical_sport(c1)
    s2 = get_canonical_sport(c2)
    if s1 and s2:
        return s1 == s2
    if not s1 and not s2:
        if w1.issubset(w2) or w2.issubset(w1):
            return True
    return False

def is_team_similar(team_a, team_b):
    t1 = clean_text(team_a)
    t2 = clean_text(team_b)
    if not t1 or not t2:
        return False
    if t1 == t2:
        return True
    w1 = set(t1.split())
    w2 = set(t2.split())
    special_tags = {"u17", "u18", "u19", "u20", "u21", "u23", "women", "fem", "b", "ii", "reserves"}
    if (w1 & special_tags) != (w2 & special_tags):
        return False
    generic_words = {"real", "city", "town", "state", "united", "sport", "sports", "live", "match", "inter", "north", "south", "east", "west", "saint", "new"}
    if w1.issubset(w2) or w2.issubset(w1):
        shorter_str = t1 if len(t1) <= len(t2) else t2
        shorter_words = w1 if len(w1) <= len(w2) else w2
        if len(shorter_words) == 1 and next(iter(shorter_words)) in generic_words:
            return False
        if len(shorter_str) >= 5:
            return True
    return False

def split_teams(event_name):
    if not event_name:
        return "", ""
    parts = re.split(r'\s+(?:vs\.?|at)\s+', str(event_name), maxsplit=1, flags=re.I)
    if len(parts) == 2:
        return parts[0].strip(), parts[1].strip()
    parts = re.split(r'\s+[-–—]\s+', str(event_name), maxsplit=1)
    if len(parts) == 2:
        return parts[0].strip(), parts[1].strip()
    return str(event_name).strip(), str(event_name).strip()

def extract_raw_stream_url(link_str):
    if not link_str:
        return ""
    link_str = str(link_str)
    url_match = re.search(r'url=([^"\'\s&]+)', link_str)
    if url_match:
        extracted = urllib.parse.unquote(url_match.group(1))
    else:
        direct_match = re.search(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', link_str)
        if direct_match:
            extracted = direct_match.group(1)
        else:
            src_match = re.search(r'src=["\']([^"\']+)["\']', link_str, flags=re.I)
            if src_match:
                extracted = src_match.group(1).strip()
            else:
                extracted = re.sub(r'<[^>]+>', '', link_str).strip()
    lower_ext = extracted.lower()
    if not extracted or "no_link" in lower_ext or "no.link" in lower_ext:
        return ""
    return extracted

def is_main_stream(link_url):
    match = re.search(r'playlist/(\d+)/', link_url)
    if match:
        stream_id = match.group(1)
        return len(stream_id) <= 6, stream_id
    return False, ""

def build_iframe_link(raw_stream_url):
    return f'<iframe src="https://ivan-player.vercel.app/?play=https://stream-proxy.goalzen.site/proxy/php?url={raw_stream_url}" style="width: 100%; aspect-ratio: 16/9; border: none;" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>'

def create_channel_entry(raw_stream_url, title):
    return {
        "link": build_iframe_link(raw_stream_url),
        "source": "tta",
        "title": title,
        "tokenApi": ""
    }

def get_server_title(idx):
    if idx == 0:
        return "GOALZEN LIVE"
    elif idx == 1:
        return "HD SERVER"
    elif idx == 2:
        return "SD SERVER"
    return f"SERVER {idx + 1}"

def run_sync():
    if not FIREBASE_URL or not FIREBASE_SECRET or not SOURCE_API_URL:
        print("[ERROR] Missing required secrets.")
        sys.exit(1)

    clean_fb_url = FIREBASE_URL.rstrip('/')
    db_endpoint = f"{clean_fb_url}/sports_live/events.json?auth={FIREBASE_SECRET}"

    print("[*] Fetching Database Events...")
    try:
        db_res = requests.get(db_endpoint, timeout=15)
        if db_res.status_code != 200:
            print(f"[!] Database request failed: {db_res.status_code}")
            sys.exit(1)
        raw_db = db_res.json()
        db_events = []
        existing_keys = set()
        max_index = -1
        if isinstance(raw_db, list):
            for idx, ev in enumerate(raw_db):
                if isinstance(ev, dict):
                    key_str = str(idx)
                    db_events.append((key_str, ev))
                    existing_keys.add(key_str)
                    max_index = max(max_index, idx)
        elif isinstance(raw_db, dict):
            for k, ev in raw_db.items():
                if isinstance(ev, dict):
                    key_str = str(k)
                    db_events.append((key_str, ev))
                    existing_keys.add(key_str)
                    if key_str.isdigit():
                        max_index = max(max_index, int(key_str))
        print(f"[+] Found {len(db_events)} events in database.")
    except Exception as e:
        print(f"[ERROR] Failed to read database: {e}")
        sys.exit(1)

    print(f"[*] Fetching API from: {SOURCE_API_URL}...")
    try:
        api_res = requests.get(SOURCE_API_URL, timeout=15)
        if api_res.status_code != 200:
            print(f"[!] API request failed: {api_res.status_code}")
            sys.exit(1)
        api_json = api_res.json()
        if isinstance(api_json, dict):
            if isinstance(api_json.get("Live_Data"), list):
                api_matches = api_json.get("Live_Data", [])
            else:
                api_matches = []
                for v in api_json.values():
                    if isinstance(v, list) and v and isinstance(v[0], dict) and ("Event_Name" in v[0] or "Link" in v[0] or "Team_A" in v[0]):
                        api_matches.extend(v)
        elif isinstance(api_json, list):
            api_matches = api_json
        else:
            api_matches = []
        print(f"[+] Loaded {len(api_matches)} matches from API.\n")
    except Exception as e:
        print(f"[ERROR] Failed to fetch API: {e}")
        sys.exit(1)

    grouped_api_matches = []
    for match in api_matches:
        if not isinstance(match, dict):
            continue
        category = match.get("Category") or match.get("League_Name") or "Sports"
        title = match.get("Event_Name") or match.get("Rivels") or ""
        team_a = match.get("Team_A") or match.get("Team A") or ""
        team_b = match.get("Team_B") or match.get("Team B") or ""

        if not team_a or not team_b:
            parsed_a, parsed_b = split_teams(title)
            team_a = team_a or parsed_a
            team_b = team_b or parsed_b

        raw_stream = extract_raw_stream_url(match.get("Link", ""))
        matched_group = None

        for grp in grouped_api_matches:
            if are_categories_matching(category, grp["category"]):
                same_teams = (
                    bool(team_a and team_b and grp["team_a"] and grp["team_b"]) and (
                        (is_team_similar(team_a, grp["team_a"]) and is_team_similar(team_b, grp["team_b"]))
                        or
                        (is_team_similar(team_a, grp["team_b"]) and is_team_similar(team_b, grp["team_a"]))
                    )
                )
                same_title = bool(clean_text(title)) and clean_text(title) == clean_text(grp["title"])
                if same_teams or same_title:
                    matched_group = grp
                    break

        if matched_group:
            if raw_stream and raw_stream not in matched_group["raw_streams"]:
                matched_group["raw_streams"].append(raw_stream)
        else:
            grouped_api_matches.append({
                "category": category,
                "title": title,
                "team_a": team_a,
                "team_b": team_b,
                "league_name": match.get("League_Name") or category,
                "league_logo": match.get("League_Logo") or match.get("Team_A_Logo") or BACKUP_LOGO,
                "team_a_logo": match.get("Team_A_Logo") or match.get("Team_Logo") or BACKUP_LOGO,
                "team_b_logo": match.get("Team_B_Logo") or match.get("Team_Logo") or BACKUP_LOGO,
                "utc_start": match.get("UTC_Start"),
                "utc_end": match.get("UTC_End"),
                "raw_streams": [raw_stream] if raw_stream else []
            })

    updated_count = 0
    unchanged_count = 0
    created_count = 0
    next_index = max_index + 1

    for grp in grouped_api_matches:
        api_cat = grp["category"]
        api_title = grp["title"]
        api_team_a = grp["team_a"]
        api_team_b = grp["team_b"]

        target_streams = []
        for s in grp["raw_streams"]:
            if s and s not in target_streams:
                target_streams.append(s)

        is_live_data = len(target_streams) > 0

        matched_db_event = None
        matched_db_idx = None

        for db_idx, db_event in db_events:
            event_info = db_event.get("eventInfo")
            if not isinstance(event_info, dict):
                event_info = {}
            db_cat = db_event.get("cat") or db_event.get("title") or ""
            db_team_a = event_info.get("teamA") or ""
            db_team_b = event_info.get("teamB") or ""
            db_event_name = event_info.get("eventName") or db_event.get("title") or ""

            if not db_team_a or not db_team_b:
                parsed_db_a, parsed_db_b = split_teams(db_event_name)
                db_team_a = db_team_a or parsed_db_a
                db_team_b = db_team_b or parsed_db_b

            if not are_categories_matching(api_cat, db_cat):
                continue

            direct_teams_match = (
                is_team_similar(api_team_a, db_team_a) and is_team_similar(api_team_b, db_team_b)
            ) or (
                is_team_similar(api_team_a, db_team_b) and is_team_similar(api_team_b, db_team_a)
            )

            fallback_title_match = bool(clean_text(api_title)) and clean_text(api_title) == clean_text(db_event_name)

            if direct_teams_match or fallback_title_match:
                matched_db_event = db_event
                matched_db_idx = db_idx
                break

        if matched_db_event is not None:
            existing_channels = matched_db_event.get("channels_data")
            if not isinstance(existing_channels, list):
                existing_channels = matched_db_event.get("channels") or []
                if not isinstance(existing_channels, list):
                    existing_channels = []

            preserved_channels = []
            for ch in existing_channels:
                if not isinstance(ch, dict):
                    continue
                ch_link = str(ch.get("link") or "").lower()
                if "no.link" in ch_link or "no_link" in ch_link:
                    continue
                if ch.get("source") == "tta":
                    continue
                preserved_channels.append(ch)

            new_tta_channels = []
            for idx, stream_url in enumerate(target_streams):
                new_tta_channels.append(create_channel_entry(stream_url, get_server_title(idx)))

            final_channels = preserved_channels + new_tta_channels

            if final_channels != existing_channels:
                patch_url = f"{clean_fb_url}/sports_live/events/{matched_db_idx}/channels_data.json?auth={FIREBASE_SECRET}"
                resp = requests.put(patch_url, json=final_channels, timeout=10)
                if resp.status_code == 200:
                    matched_db_event["channels_data"] = final_channels
                    updated_count += 1
                    status_label = "LIVE" if is_live_data else "EMPTY"
                    print(f"[UPDATED] Event #{matched_db_idx} '{api_title}' -> Synced {len(new_tta_channels)} TTA stream(s) [{status_label}].")
                else:
                    print(f"[!] Failed to update #{matched_db_idx}: {resp.status_code}")
            else:
                unchanged_count += 1
                print(f"[UNCHANGED] Event #{matched_db_idx} '{api_title}' -> Already up to date.")
        else:
            while str(next_index) in existing_keys:
                next_index += 1

            now_utc = datetime.now(timezone.utc)
            start_utc = grp["utc_start"] or now_utc.strftime("%Y/%m/%d %H:%M:%S +0000")
            end_utc = grp["utc_end"] or (now_utc + timedelta(hours=3)).strftime("%Y/%m/%d %H:%M:%S +0000")

            team_a_final = api_team_a or grp["league_name"] or "Team A"
            team_b_final = api_team_b or grp["league_name"] or "Team B"

            initial_tta_channels = []
            for idx, stream_url in enumerate(target_streams):
                initial_tta_channels.append(create_channel_entry(stream_url, get_server_title(idx)))

            new_event_obj = {
                "cat": api_cat,
                "title": grp["league_name"] or api_cat,
                "league_logo": grp["league_logo"],
                "id": int(time.time() * 1000) % 1000000000,
                "channels_data": initial_tta_channels,
                "eventInfo": {
                    "Status": "Upcoming",
                    "eventName": api_title or f"{team_a_final} vs {team_b_final}",
                    "isHot": "0",
                    "startTime": start_utc,
                    "endTime": end_utc,
                    "teamA": team_a_final,
                    "teamAFlag": grp["team_a_logo"],
                    "teamB": team_b_final,
                    "teamBFlag": grp["team_b_logo"]
                }
            }

            put_url = f"{clean_fb_url}/sports_live/events/{next_index}.json?auth={FIREBASE_SECRET}"
            put_resp = requests.put(put_url, json=new_event_obj, timeout=10)
            if put_resp.status_code == 200:
                print(f"[CREATED] Event #{next_index} '{api_title}' added as new match.")
                new_key = str(next_index)
                db_events.append((new_key, new_event_obj))
                existing_keys.add(new_key)
                next_index += 1
                created_count += 1
            else:
                print(f"[!] Failed to create #{next_index}: {put_resp.status_code}")

    print("\n" + "=" * 50)
    print("                SYNC REPORT SUMMARY                ")
    print("=" * 50)
    print(f"Total Unique Matchups Processed: {len(grouped_api_matches)}")
    print(f"Total Existing Events Updated   : {updated_count}")
    print(f"Total Existing Events Unchanged : {unchanged_count}")
    print(f"Total New Events Created        : {created_count}")
    print("=" * 50)

if __name__ == "__main__":
    run_sync()
