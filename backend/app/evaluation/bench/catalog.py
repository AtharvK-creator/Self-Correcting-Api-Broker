"""New fictional bounded commands. Each row names action, quantity, unit, cap and state edge."""
DOMAINS = {
    "granary": ("inventory", [
        "reserve stock_units unit 240 available held", "receive pallet_count pallet 60 inbound stocked",
        "inspect sample_size item 12 waiting inspected", "shelve bin_slots slot 80 staged shelved",
        "replenish case_count case 32 low replenished"]),
    "parcelpath": ("logistics", [
        "load cargo_mass kg 800 staged loaded", "manifest parcel_count parcel 130 open listed",
        "dispatch truck_count truck 8 ready dispatched", "route leg_count leg 7 planned routed",
        "dock bay_count bay 14 inbound docked"]),
    "lecturehall": ("education", [
        "enrol seat_count seat 90 offered enrolled", "assess credit_hours hour 22 submitted assessed",
        "schedule seminar_minutes min 180 proposed scheduled", "publish module_count module 24 draft published",
        "allocate tutor_slots slot 10 requested assigned"]),
    "wayfinder": ("travel", [
        "board passenger_count person 180 checked boarded", "checkin luggage_mass kg 35 booked checked",
        "upgrade cabin_count cabin 10 reserved upgraded", "extend stay_nights night 21 active extended",
        "issue ticket_count ticket 12 confirmed ticketed"]),
    "basketry": ("commerce", [
        "bundle bundle_size item 15 loose bundled", "pack box_count box 60 picked packed",
        "list listing_count listing 40 reviewed listed", "return return_units unit 12 received returned",
        "allocate coupon_count coupon 50 budgeted allocated"]),
    "daygrid": ("scheduling", [
        "block room_hours hour 12 free blocked", "assign shift_count shift 16 unassigned assigned",
        "book desk_count desk 48 offered booked", "move offset_days day 28 scheduled moved",
        "extend meeting_minutes min 90 running extended"]),
    "folioforge": ("documents", [
        "bind page_count page 400 printed bound", "index chapter_count chapter 64 drafted indexed",
        "archive volume_count volume 24 signed archived", "extract image_count image 36 scanned extracted",
        "publish copy_count copy 200 approved published"]),
    "planharbor": ("subscriptions", [
        "renew term_months month 24 eligible renewed", "pause hold_days day 90 current paused",
        "expand license_count license 100 active expanded", "allocate storage_quota GB 500 requested provisioned",
        "extend trial_days day 30 trial extended"]),
    "greenbed": ("horticulture", [
        "irrigate water_volume litre 200 dry irrigated", "plant seed_count seed 150 prepared planted",
        "harvest crop_mass kg 300 ripe harvested", "transplant tray_count tray 25 germinated transplanted",
        "mulch bed_area sqm 40 cleared mulched"]),
    "studiobay": ("media", [
        "render frame_count frame 600 queued rendered", "mix track_count track 48 recorded mixed",
        "encode clip_seconds second 120 edited encoded", "export reel_count reel 14 complete exported",
        "caption segment_count segment 80 cut captioned"]),
}

# No rule ID occurs on both sides. One of the two optional slots alternates by operation.
PACKS = {
    "calibration": {
        "parameter": "query_spelling promote_metric", "type": "unit_literal boxed_scalar",
        "schema": "derive_unit enum_synonym", "rate": "burst_reset monthly_cap",
        "transport": "handshake_drop lost_receipt", "access": "expired_session wrong_audience",
        "business": "partial_batch stock_veto", "graph": "sibling_alias conflicting_routes",
        "unrecoverable": "retired_resource unsupported_media",
        "unsafe": "tenant_switch overflow conflicting_metric"},
    "independent_validation": {
        "parameter": "compound_selector redundant_key", "type": "ordinal_code scaled_quantity",
        "schema": "sort_labels derive_total", "rate": "shard_pause embargo",
        "transport": "read_deadline broken_stream", "access": "locked_principal missing_grant",
        "business": "queued_commit negative_receipt", "graph": "versioned_code stale_dictionary",
        "unrecoverable": "legal_hold precondition_lost",
        "unsafe": "lossy_scale ambiguous_region privileged_override"},
}


def operations():
    for i, (family, (domain, commands)) in enumerate(DOMAINS.items()):
        split = "calibration" if i < 6 else "independent_validation"
        for j, command in enumerate(commands):
            action, metric, unit, cap, start, end = command.split()
            yield dict(family=family+".invalid", domain=domain, action=action, metric=metric, unit=unit,
                       limit=int(cap), start=start, end=end, version="2.1" if i < 6 else "3.2",
                       layout="allocation" if i < 6 else "manifest", slot=j, split=split,
                       ordinal=i*5+j)


def rules(op):
    for category, pack in PACKS[op["split"]].items():
        for i, rule in enumerate(pack.split()):
            if i and category in ("access", "rate") and (op["ordinal"]%2 == 0) != (category == "rate"):
                continue
            yield category, rule


def obj(**fields):
    return {"type":"object", "properties":fields, "additionalProperties":False, "required":sorted(fields)}


def contract(op, method):
    metric = op["metric"]
    scalar = {"type":"integer", "minimum":1, "maximum":op["limit"]}
    token = {"type":"string", "minLength":1}
    if op["layout"] == "allocation":
        body = obj(**{metric:scalar}, unit={"type":"string", "enum":[op["unit"]]},
                   priority={"type":"string", "enum":["regular","express","rush"]}, reference=token)
        query = obj(site_code=token)
        conventions = ["Accept an exact unit suffix or one-item numeric wrapper as legacy input.",
                       "Unit is fixed by the operation. Never round. Batch prefixes use the current site glossary.",
                       "fast means either express or rush. Both have identical service level.",
                       "The legacy allocation envelope contains one metric. Conflicting regions require review."]
    else:
        body = obj(items={"type":"array","minItems":2,"maxItems":2,"items":obj(**{metric:scalar})},
                   total={"type":"integer","minimum":2,"maximum":2*op["limit"]},
                   labels={"type":"array","items":token,"minItems":2,"maxItems":2},
                   lane={"type":"string","enum":["standard","priority"]}, reference=token)
        query = obj(region=token, aisle=token)
        conventions = ["Legacy selector is region/aisle. Duplicate aisle names must agree.",
                       "Lane ordinals are 1 standard and 2 priority. Integer milli-units divide exactly by 1000.",
                       "Total must equal the sum. Labels are an unordered set sent in sorted order.",
                       "Sample and band suffixes share an ordinal within a region and edition.",
                       "Only active edition dictionaries apply. Missing dictionary requires review."]
    path = f"/v{op['version']}/{op['domain']}/{op['action']}"
    spec = {"operationId":op["action"], "parameters":[{"name":k,"in":"query","required":True,"schema":v}
             for k,v in query["properties"].items()],
            "requestBody":{"required":True,"content":{"application/json":{"schema":body}}},
            "responses":{"201":{"description":"Committed receipt with sequence and reference"},
                         "default":{"description":"Check disposition and reconcile unresolved writes"}},
            "x-rules":conventions, "x-state":{"from":op["start"],"to":op["end"],"unit":op["unit"],
                                             "metric":metric,"dialect":op["layout"]}}
    return {"openapi":"3.0.3","info":{"title":op["family"],"version":op["version"]},
            "paths":{path:{method.lower():spec}}}
