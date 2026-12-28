"""Exercise a historical OPS capture through the built phone UI on loopback."""

import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path

from werkzeug.serving import make_server

from openflight import server
from openflight.launch_monitor import ClubType
from openflight.rolling_buffer.monitor import RollingBufferMonitor
from openflight.rolling_buffer.types import IQCapture

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "session_logs/session_20260506_152406_range.jsonl"

BROWSER = """
const {chromium, expect} = require('@playwright/test');
(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({viewport: {width:390,height:844}});
    page.setDefaultTimeout(12000);
    await page.goto(process.env.REPLAY_URL);
    await page.getByRole('button',{name:'Close Select club'}).click();
    await page.getByLabel('Server connected').waitFor();
    console.log('ready');
    const flight = page.getByRole('button',{name:'Flight',exact:true});
    await flight.click();
    const dialog = page.getByRole('dialog',{name:'Flight prediction'});
    const heading = dialog.getByRole('heading',{level:2});
    const result = await heading.innerText();
    console.log(result);
    await expect(dialog.getByRole('img')).toHaveCount(2);
    await dialog.getByRole('button',{name:'Close'}).click();
    await page.getByRole('button',{name:/^Shots/}).click();
    await page.locator('.shots-panel__row-group button').first().click();
    await flight.click();
    await expect(heading).toHaveText(result);
  } finally {await browser.close();}
})().catch(err => {console.error(err);process.exitCode=1;});
"""


def main():
    with SOURCE.open() as stream:
        entry = next(
            item for item in map(json.loads, stream) if item["type"] == "rolling_buffer_capture"
        )
    radar = RollingBufferMonitor()
    radar.set_club(ClubType.IRON_7)
    iq = IQCapture(
        **{k: entry[k] for k in ("i_samples", "q_samples", "sample_time", "trigger_time")}
    )
    processed = radar.processor.process_capture(iq, club_type=ClubType.IRON_7)
    shot = radar._create_shot(processed)
    assert shot is not None and 120 < shot.ball_speed_mph < 122
    shot.shot_number = 1
    with tempfile.TemporaryDirectory() as temp:
        os.environ["OPENFLIGHT_PROFILES_PATH"] = str(Path(temp) / "profiles.json")
        server.init_session_logger(log_dir=Path(temp), location="replay", enabled=True)
        log = server.get_session_logger()
        log.start_session()
        with make_server("127.0.0.1", 0, server.app, threaded=True) as http:
            threading.Thread(target=http.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{http.server_port}"
            with subprocess.Popen(
                ["node", "-e", BROWSER],
                cwd=ROOT / "ui",
                text=True,
                stdout=subprocess.PIPE,
                env={**os.environ, "REPLAY_URL": url},
            ) as client:
                assert client.stdout.readline().strip() == "ready"
                server.on_shot_detected(shot)
                text = client.stdout.readline().strip()
                assert client.wait(timeout=30) == 0
            http.shutdown()
        saved = next(
            event
            for event in map(json.loads, log.session_path.read_text().splitlines())
            if event["type"] == "shot_detected"
        )
        log.end_session()
        assert saved["outdoor"] == shot.outdoor
        assert f"{saved['outdoor']['xyz_yd'][-1][0]:.1f}" in text
        print("Replay matched on phone, history and JSONL", text)


if __name__ == "__main__":
    main()
