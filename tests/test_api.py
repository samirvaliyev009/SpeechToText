import io
import time
import zipfile

import pytest

UPLOAD = "/api/uploads"


def wait(client, recording_id, *statuses, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        data = client.get(f"/api/recordings/{recording_id}").json()
        if data["status"] in statuses:
            return data
        time.sleep(0.05)
    raise AssertionError(f"status is {data['status']}, expected {statuses}: {data['error']}")


def upload(client, tone, name="Yazı.wav"):
    response = client.post(UPLOAD, params={"filename": name}, content=tone)
    assert response.status_code == 201, response.text
    return wait(client, response.json()["id"], "ready")


def item(start, end, text, confidence="ok", guess=None, words=None, p=0.99):
    words = words or [[w, start, end, p] for w in text.split()]
    return {"start": start, "end": end, "text": text, "confidence": confidence, "score": p, "language": "az",
            "words": words, "guess": guess}  # fmt: skip


GOOD = [
    {"type": "stage", "stage": "loading"},
    {"type": "stage", "stage": "transcribing"},
    {"type": "language", "language": "az", "probability": None},
    {"type": "segments", "items": [item(0, 2, "Salam, əziz dostlar!"), item(2.2, 4, "Bakı şəhəri gözəldir.", "uncertain", p=0.5)]},
    {"type": "segments", "items": [item(8, 10, "[anlaşılmır]", "unclear", "nəsə dedi", [["nəsə", 8, 9, 0.2]])]},
    {"type": "checkpoint", "position": 12.0},
    {"type": "done"},
]


def transcribe(client, recording_id, **options):
    return client.post("/api/transcriptions", json={"recording_ids": [recording_id], **options})


@pytest.fixture
def done(client, tone, worker):
    worker.script = GOOD
    recording = upload(client, tone)
    assert transcribe(client, recording["id"]).status_code == 202
    return wait(client, recording["id"], "done")


def test_upload_rejects_bad_files(client, tone):
    cases = [("a.exe", tone, 415), ("a.wav", b"", 422), ("a.mp3", b"\x01\x02" * 9000, 422), ("a.mp4", b"not a video", 422)]
    before = client.get("/api/recordings").json()["total"]
    for name, body, code in cases:
        response = client.post(UPLOAD, params={"filename": name}, content=body)
        assert response.status_code == code, name
        assert response.json()["detail"]
    assert client.get("/api/recordings").json()["total"] == before


def test_upload_size_limit(client, tone):
    client.put("/api/settings", json={"max_upload_mb": 1})
    try:
        big = tone + b"\0" * 1024 * 1024
        assert client.post(UPLOAD, params={"filename": "a.wav"}, content=big).status_code == 413

        def stream():  # without a Content-Length header
            yield big

        assert client.post(UPLOAD, params={"filename": "a.wav"}, content=stream()).status_code == 413
    finally:
        client.put("/api/settings", json={"max_upload_mb": 2048})


def test_original_is_kept_byte_for_byte(client, tone):
    recording = upload(client, tone, "../../Əsas yazı.wav")
    assert recording["filename"] == "Əsas yazı.wav"
    assert recording["duration"] == pytest.approx(12, abs=0.1)
    response = client.get(f"/api/recordings/{recording['id']}/original")
    assert response.content == tone
    assert "filename*=UTF-8''%C6%8Fsas%20yaz%C4%B1.wav" in response.headers["content-disposition"]
    part = client.get(f"/api/recordings/{recording['id']}/audio", headers={"Range": "bytes=100-199"})
    assert part.status_code == 206 and len(part.content) == 100
    assert len(client.get(f"/api/recordings/{recording['id']}/peaks").json()) == 240


def test_transcription_result(client, done, worker):
    assert worker.jobs[-1]["language"] == "az"
    assert [s["text"] for s in done["segments"]] == ["Salam, əziz dostlar!", "Bakı şəhəri gözəldir.", "[anlaşılmır]"]
    assert done["segments"][1]["tail"] == "\n\n"  # the long pause starts a new paragraph
    assert done["word_count"] == 6
    assert done["detected_language"] == "az" and done["model_name"] == "Azərbaycan Turbo"
    assert done["processing_seconds"] is not None


def test_edit_segments_and_reset(client, done):
    first, second = done["segments"][:2]
    url = f"/api/recordings/{done['id']}"
    body = {"changes": [{"id": first["id"], "text": "Salam, hörmətli dostlar!"}, {"id": second["id"], "reviewed": True}]}
    assert client.patch(f"{url}/segments", json=body).json() == {"word_count": 6, "edited": True}
    saved = client.get(url).json()
    assert saved["segments"][0]["text"] == "Salam, hörmətli dostlar!" and saved["segments"][0]["edited"]
    assert saved["segments"][1]["reviewed"]
    client.post(f"{url}/reset")
    saved = client.get(url).json()
    assert saved["segments"][0]["text"] == "Salam, əziz dostlar!" and not saved["edited"]
    assert client.patch(f"{url}/segments", json={"changes": [{"id": 10**9, "text": "x"}]}).status_code == 409


def test_edit_full_text(client, done):
    url = f"/api/recordings/{done['id']}"
    text = "Salam, dostlar! Bakı çox gözəldir.\n\nSon söz."
    result = client.put(f"{url}/text", json={"text": text}).json()
    assert "".join(s["text"] + s["tail"] for s in result["segments"]).strip() == text
    assert client.get(url).json()["segments"][0]["text"] == "Salam, dostlar!"


@pytest.mark.parametrize("timestamps", [False, True])
@pytest.mark.parametrize("mark", [False, True])
def test_exports(client, done, timestamps, mark):
    def get(kind):
        response = client.get(
            f"/api/recordings/{done['id']}/export",
            params={"format": kind, "timestamps": timestamps, "mark_uncertain": mark},
        )
        assert response.status_code == 200
        assert f"filename*=UTF-8''Yaz%C4%B1.{kind}" in response.headers["content-disposition"]
        return response.content

    text = get("txt").decode("utf-8-sig")
    assert "Salam, əziz dostlar!" in text and ("[00:00:02 – 00:00:04]" in text) == timestamps
    assert ("gözəldir. [?]" in text) == mark
    with zipfile.ZipFile(io.BytesIO(get("docx"))) as archive:
        xml = archive.read("word/document.xml").decode()
    assert "Bakı şəhəri gözəldir." in xml and ("00:00:02" in xml) == timestamps
    assert get("pdf").startswith(b"%PDF")
    assert "00:00:02,200 --> 00:00:04,000" in get("srt").decode("utf-8-sig")
    assert get("vtt").startswith(b"WEBVTT\n\n00:00:00.000 --> 00:00:02.000")
    assert client.get(f"/api/recordings/{done['id']}/export", params={"format": "json"}).json()["segments"][2]["confidence"] == "unclear"


def test_failure_is_kept_in_history_and_can_be_retried(client, tone, worker):
    recording = upload(client, tone, "xətalı.wav")
    worker.script = [{"type": "segments", "items": [item(0, 1, "Yarımçıq")]}, {"type": "error", "code": "memory", "message": "x"}]
    transcribe(client, recording["id"])
    failed = wait(client, recording["id"], "failed")
    assert "Yaddaş çatmadı" in failed["error"]
    assert [s["text"] for s in failed["segments"]] == ["Yarımçıq"]
    failures = client.get("/api/dashboard").json()["failures"]
    assert failures[0]["filename"] == "xətalı.wav" and failures[0]["can_retry"]
    worker.script = GOOD
    transcribe(client, recording["id"])
    assert len(wait(client, recording["id"], "done")["segments"]) == 3
    assert client.get("/api/dashboard").json()["failures"][0]["filename"] == "xətalı.wav"


def test_failure_before_the_start_is_not_shown_as_done(client, tone, worker):
    from app import config

    recording = upload(client, tone, "itmiş.wav")
    source = next(config.UPLOAD_DIR.glob(f"{recording['id']}*"))
    source.rename(source.with_suffix(".away"))
    transcribe(client, recording["id"])
    failed = wait(client, recording["id"], "failed", "done")
    assert failed["status"] == "failed" and "tapılmadı" in failed["error"] and not failed["has_text"]


def test_failed_retry_of_a_failed_job_stays_failed(client, tone, worker):
    recording = upload(client, tone, "iki dəfə.wav")
    for text in ("Birinci", "İkinci"):
        worker.script = [{"type": "segments", "items": [item(0, 1, text)]}, {"type": "error", "code": "engine", "message": text}]
        transcribe(client, recording["id"])
        time.sleep(0.8)
    failed = wait(client, recording["id"], "failed", "done")
    assert failed["status"] == "failed" and [s["text"] for s in failed["segments"]] == ["Birinci"]


def test_failed_retry_keeps_the_earlier_text(client, done, worker):
    client.patch(f"/api/recordings/{done['id']}/segments", json={"changes": [{"id": done["segments"][0]["id"], "text": "Düzəliş"}]})
    worker.script = [{"type": "segments", "items": [item(0, 1, "Yeni")]}, {"type": "error", "code": "engine", "message": "boom"}]
    transcribe(client, done["id"])
    time.sleep(0.3)
    after = wait(client, done["id"], "done")
    assert after["segments"][0]["text"] == "Düzəliş" and len(after["segments"]) == 3
    assert after["last_job"]["status"] == "failed" and not after["last_job"]["is_active"]


def test_crashed_process_resumes_from_the_checkpoint(client, tone, worker, monkeypatch):
    recording = upload(client, tone, "davam.wav")
    first = [
        {"type": "segments", "items": [item(0, 2, "Birinci hissə.")]},
        {"type": "checkpoint", "position": 5.0},
        {"type": "segments", "items": [item(5, 6, "Yarımçıq hissə")]},
        None,  # the process ends
    ]
    second = [{"type": "segments", "items": [item(5, 8, "İkinci hissə.")]}, {"type": "done"}]
    scripts = [second, first]
    original = worker.send

    def send(self, job):
        type(self).script = scripts.pop()
        original(self, job)

    monkeypatch.setattr(worker, "send", send)
    transcribe(client, recording["id"])
    result = wait(client, recording["id"], "done")
    assert [s["text"] for s in result["segments"]] == ["Birinci hissə.", "İkinci hissə."]
    assert worker.jobs[-1]["start_at"] == 5.0


def test_closing_the_application_pauses_the_job(client, tone, worker):
    from app import jobs, main

    recording = upload(client, tone, "fasilə.wav")
    worker.script = [
        {"type": "segments", "items": [item(0, 2, "Birinci hissə.")]},
        {"type": "checkpoint", "position": 5.0},
        {"type": "stage", "stage": "transcribing"},
    ]
    transcribe(client, recording["id"])
    for _ in range(jobs.MAX_ATTEMPTS + 1):  # any number of orderly restarts is fine
        wait(client, recording["id"], "processing")
        time.sleep(0.4)
        worker.script = [{"type": "stage", "stage": "transcribing"}]
        main.manager.stop()
        assert client.get(f"/api/recordings/{recording['id']}").json()["status"] == "queued"
        main.manager = jobs.JobManager()
        main.manager.start()
    worker.script = [{"type": "segments", "items": [item(5, 8, "İkinci hissə.")]}, {"type": "done"}]
    main.manager.stop()
    main.manager = jobs.JobManager()
    main.manager.start()
    result = wait(client, recording["id"], "done")
    assert [s["text"] for s in result["segments"]] == ["Birinci hissə.", "İkinci hissə."]
    assert worker.jobs[-1]["start_at"] == 5.0


def test_cancel_queued_and_running(client, tone, worker):
    worker.script = [{"type": "stage", "stage": "transcribing"}]  # never finishes
    running, waiting = upload(client, tone, "a.wav"), upload(client, tone, "b.wav")
    client.post("/api/transcriptions", json={"recording_ids": [running["id"], waiting["id"]]})
    wait(client, running["id"], "processing")
    queue = client.get("/api/queue").json()["items"]
    assert [i["status"] for i in queue] == ["processing", "queued"]
    client.post(f"/api/recordings/{waiting['id']}/cancel")
    wait(client, waiting["id"], "cancelled")
    client.post(f"/api/recordings/{running['id']}/cancel")
    stopped = wait(client, running["id"], "cancelled")
    assert not stopped["has_text"]  # stopped before any text, which is not the same as "no speech"
    assert client.get("/api/queue").json()["items"] == []


def test_recording_without_speech(client, tone, worker):
    worker.script = [{"type": "done"}]
    recording = upload(client, tone, "sakit.wav")
    transcribe(client, recording["id"])
    result = wait(client, recording["id"], "done")
    assert result["has_text"] and result["segments"] == [] and result["word_count"] == 0
    url = f"/api/recordings/{recording['id']}"
    client.put(f"{url}/text", json={"text": "Əl ilə yazılıb."})
    assert client.get(url).json()["segments"][0]["text"] == "Əl ilə yazılıb."


def test_delete_while_running(client, tone, worker):
    from app import config

    worker.script = [{"type": "stage", "stage": "transcribing"}]
    recording = upload(client, tone, "silinəcək.wav")
    transcribe(client, recording["id"])
    wait(client, recording["id"], "processing")
    assert client.delete(f"/api/recordings/{recording['id']}").status_code == 200
    assert client.get(f"/api/recordings/{recording['id']}").status_code == 404
    assert not list(config.UPLOAD_DIR.glob(f"{recording['id']}*"))
    assert not (config.MEDIA_DIR / recording["id"]).exists()


def test_history_search_filter_and_sort(client, tone, worker):
    worker.script = GOOD
    names = ["Zəfər 100%.wav", "Çay süfrəsi.wav", "Əsas görüş.wav"]
    ids = {n: upload(client, tone, n)["id"] for n in names}

    def listed(**params):
        found = client.get("/api/recordings", params={"size": 100, **params}).json()["items"]
        return [r["filename"] for r in found if r["id"] in ids.values()]

    assert listed(sort="name", order="asc") == [names[1], names[2], names[0]]
    assert listed(sort="created", order="desc") == names[::-1]
    assert listed(search="CAY SUFRESI") == [names[1]]
    assert listed(search="100%") == [names[0]] and listed(search="1_0%") == []
    assert listed(date_from="2000-01-01T00:00:00Z", date_to="2001-01-01T00:00:00Z") == []
    assert len(listed(date_from="2000-01-01T00:00:00+04:00")) == 3
    transcribe(client, ids[names[2]])
    wait(client, ids[names[2]], "done")
    assert listed(search="baki seheri") == [names[2]]
    assert listed(status="done") == [names[2]] and len(listed(status="ready")) == 2


def test_settings_are_validated_and_saved(client):
    assert client.put("/api/settings", json={"default_language": "xx"}).status_code == 422
    assert client.put("/api/settings", json={"model": "yoxdur"}).status_code == 422
    assert client.put("/api/settings", json={"max_upload_mb": 0}).status_code == 422
    changed = {"default_language": "auto", "export_format": "pdf", "autosave": False, "playback_bitrate": 96}
    client.put("/api/settings", json=changed)
    assert client.get("/api/settings").json().items() >= changed.items()
    client.put("/api/settings", json={"default_language": "az", "export_format": "docx", "autosave": True, "playback_bitrate": 128})


def test_dashboard_totals(client, done):
    data = client.get("/api/dashboard", params={"days": 7}).json()
    assert data["recordings"] >= data["transcribed"] >= 1
    assert len(data["series"]) == 7 and data["series"][-1]["words"] >= 6
    assert data["recent"][0]["id"] == done["id"]


def test_missing_model_is_reported(client, tone, worker):
    recording = upload(client, tone)
    response = transcribe(client, recording["id"], model="large-v3")
    assert response.status_code == 409 and "model" in response.json()["detail"].lower()


def test_estimate(client, tone):
    recording = upload(client, tone)
    data = client.post("/api/estimate", json={"recording_ids": [recording["id"]]}).json()
    assert data["model"] == "az-turbo" and data["processing_seconds"] > 0 and data["ram_needed_gb"] > 0


def test_other_websites_are_refused(client):
    assert client.get("/api/health", headers={"Host": "evil.example"}).status_code == 403
    assert client.post("/api/system/shutdown", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.put("/api/settings", json={}, headers={"Origin": "http://127.0.0.1:8000"}).status_code == 200


def test_website_and_unknown_addresses(client):
    page = client.get("/tarixce")
    assert page.status_code == 200 and '<html lang="az">' in page.text
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert client.get("/api/yoxdur").status_code == 404
    assert "<html" in client.get("/../../README.md").text
