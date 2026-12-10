# -*- coding: utf-8 -*-
import base64
import hashlib
import hmac
import json
import logging
import os
import time
import urllib.request
import uuid
import secrets_local
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from ask_sdk_core.skill_builder import SkillBuilder
from ask_sdk_core.dispatch_components import (
    AbstractRequestHandler,
    AbstractExceptionHandler,
)
from ask_sdk_core.utils import is_request_type, is_intent_name
from ask_sdk_model.interfaces.alexa.presentation.apl import RenderDocumentDirective

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

JST = timezone(timedelta(hours=9))
API_HOST = "https://api.switch-bot.com"


# 表示対象にするデバイスタイプ(deviceList の deviceType)
TEMP_HUM_TYPES = {
    "Meter",
    "MeterPlus",
    "MeterPro",
    "MeterPro(CO2)",
    "WoIOSensor",
    "Hub 2",
    "Hub 3",
    "Hub 4",
    "WeatherStation",
}
OTHER_SENSOR_TYPES = {
    "Contact Sensor",
    "Motion Sensor",
    "Presence Sensor",
    "Water Detector",
}
SENSOR_TYPES = TEMP_HUM_TYPES | OTHER_SENSOR_TYPES


# ---------- SwitchBot API ----------
def _headers():
    token = secrets_local.SWITCHBOT_TOKEN
    secret = secrets_local.SWITCHBOT_SECRET
    t = str(int(time.time() * 1000))
    nonce = str(uuid.uuid4())
    msg = (token + t + nonce).encode("utf-8")
    sign = base64.b64encode(
        hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).digest()
    ).decode("utf-8")
    return {
        "Authorization": token,
        "sign": sign,
        "nonce": nonce,
        "t": t,
        "Content-Type": "application/json; charset=utf8",
    }


def api_get(path):
    req = urllib.request.Request(API_HOST + path, headers=_headers())
    with urllib.request.urlopen(req, timeout=4) as res:
        data = json.loads(res.read().decode("utf-8"))
    if data.get("statusCode") != 100:
        raise RuntimeError("SwitchBot API error: %s" % data)
    return data["body"]


def fetch_sensors():
    """センサー一覧 + 各ステータスを取得して表示用dictのリストを返す"""
    devices = api_get("/v1.1/devices").get("deviceList", [])
    targets = [d for d in devices if d.get("deviceType") in SENSOR_TYPES]

    def one(dev):
        try:
            status = api_get("/v1.1/devices/%s/status" % dev["deviceId"])
            return format_sensor(dev, status)
        except Exception as e:
            logger.error("status error %s: %s", dev.get("deviceId"), e)
            return {
                "name": dev.get("deviceName", "?"),
                "main": "取得失敗",
                "sub": "",
                "extra": "",
                "battery": "",
                "speech": "",
            }

    with ThreadPoolExecutor(max_workers=8) as ex:
        return list(ex.map(one, targets))


# ---------- 表示用に整形 ----------
def format_sensor(dev, s):
    name = dev.get("deviceName", "?")
    dtype = dev.get("deviceType")
    main, sub, extra, speech = "", "", "", ""

    if dtype in TEMP_HUM_TYPES:
        temp, hum = s.get("temperature"), s.get("humidity")
        main = "%.1f℃" % temp if temp is not None else "--"
        sub = "湿度 %s%%" % hum if hum is not None else ""

        parts = []
        if s.get("CO2") is not None:
            parts.append("CO2 %sppm" % s["CO2"])
        if s.get("lightLevel") is not None:
            max_level = 20 if dtype == "Hub 2" else 10  # Hub 2 は 1~20、Hub 3/4 は 1~10
            parts.append("照度 %s/%d" % (s["lightLevel"], max_level))
        if s.get("moveDetected") is not None:
            parts.append("人感 検知中" if s["moveDetected"] else "人感 なし")
        extra = " / ".join(parts)

        if temp is not None:
            speech = "%sは%.1f度、湿度%s%%です。" % (name, temp, hum)
            if s.get("CO2") is not None:
                speech += "CO2濃度は%sppmです。" % s["CO2"]
    elif dtype == "Contact Sensor":
        state = s.get("openState")
        main = {"open": "開", "close": "閉", "timeOutNotClose": "閉め忘れ"}.get(
            state, "--"
        )
        sub = "動き検知中" if s.get("moveDetected") else ""
    elif dtype == "Motion Sensor":
        main = "検知中" if s.get("moveDetected") else "なし"
    elif dtype == "Presence Sensor":
        main = "在室" if s.get("Detected") else "不在"
    elif dtype == "Water Detector":
        main = "漏水検知!" if s.get("status") == 1 else "異常なし"
        speech = "%sで漏水を検知しました。" % name if s.get("status") == 1 else ""

    battery = s.get("battery")
    return {
        "name": name,
        "main": main,
        "sub": sub,
        "extra": extra,
        "battery": "電池 %s%%" % battery if battery is not None else "",
        "speech": speech,
    }


# ---------- APL ----------
APL_DOC = {
    "type": "APL",
    "version": "1.6",
    "mainTemplate": {
        "parameters": ["payload"],
        "items": [
            {
                "type": "Container",
                "width": "100vw",
                "height": "100vh",
                "backgroundColor": "#0f172a",
                "paddingLeft": "4vw",
                "paddingRight": "4vw",
                "paddingTop": "3vh",
                "items": [
                    {
                        "type": "Text",
                        "text": "センサー  ${payload.sensors.updated} 更新",
                        "fontSize": "5vh",
                        "color": "#e2e8f0",
                        "height": "9vh",
                    },
                    {
                        "type": "GridSequence",
                        "width": "100%",
                        "height": "84vh",
                        "scrollDirection": "vertical",
                        "childWidth": "33.3%",
                        "childHeight": "32vh",
                        "data": "${payload.sensors.items}",
                        "items": [
                            {
                                "type": "Container",
                                "backgroundColor": "#1e293b",
                                "paddingLeft": "1.5vw",
                                "paddingTop": "1vh",
                                "borderRadius": "12dp",
                                "item": [],
                                "items": [
                                    {
                                        "type": "Text",
                                        "text": "${data.name}",
                                        "fontSize": "3.2vh",
                                        "color": "#94a3b8",
                                        "maxLines": 1,
                                    },
                                    {
                                        "type": "Text",
                                        "text": "${data.main}",
                                        "fontSize": "7vh",
                                        "fontWeight": "bold",
                                        "color": "#ffffff",
                                        "maxLines": 1,
                                    },
                                    {
                                        "type": "Text",
                                        "text": "${data.sub}",
                                        "fontSize": "3.2vh",
                                        "color": "#cbd5e1",
                                        "maxLines": 1,
                                    },
                                    {
                                        "type": "Text",
                                        "text": "${data.extra}",
                                        "fontSize": "3.2vh",
                                        "color": "#7dd3fc",
                                        "maxLines": 1,
                                    },
                                    {
                                        "type": "Text",
                                        "text": "${data.battery}",
                                        "fontSize": "2.6vh",
                                        "color": "#64748b",
                                    },
                                ],
                            }
                        ],
                    },
                ],
            }
        ],
    },
}


def supports_apl(handler_input):
    iface = handler_input.request_envelope.context.system.device.supported_interfaces
    return iface.alexa_presentation_apl is not None


# ---------- Handlers ----------
class ShowSensorsHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_request_type("LaunchRequest")(handler_input) or is_intent_name(
            "ShowSensorsIntent"
        )(handler_input)

    def handle(self, handler_input):
        sensors = fetch_sensors()
        now = datetime.now(JST).strftime("%H:%M")

        if not sensors:
            speech = "対応するセンサーが見つかりませんでした。"
            return handler_input.response_builder.speak(speech).response

        speech = "".join(s["speech"] for s in sensors if s["speech"])[:300]
        speech = speech or "%d台のセンサーを表示します。" % len(sensors)

        rb = handler_input.response_builder.speak(speech)
        if supports_apl(handler_input):
            rb.add_directive(
                RenderDocumentDirective(
                    token="sensors",
                    document=APL_DOC,
                    datasources={
                        "payload": {"sensors": {"updated": now, "items": sensors}}
                    },
                )
            )
        # 画面を残すためセッションを維持
        rb.ask("更新と言うと最新の値に更新します。")
        return rb.response


class HelpHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_intent_name("AMAZON.HelpIntent")(handler_input)

    def handle(self, handler_input):
        text = "センサーを見せてと言うと、SwitchBotのセンサーの値を表示します。"
        return handler_input.response_builder.speak(text).ask(text).response


class StopHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return (
            is_intent_name("AMAZON.StopIntent")(handler_input)
            or is_intent_name("AMAZON.CancelIntent")(handler_input)
            or is_intent_name("AMAZON.NavigateHomeIntent")(handler_input)
        )

    def handle(self, handler_input):
        return handler_input.response_builder.speak("終了します。").response


class FallbackHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_intent_name("AMAZON.FallbackIntent")(handler_input)

    def handle(self, handler_input):
        text = "センサーを見せて、と話しかけてください。"
        return handler_input.response_builder.speak(text).ask(text).response


class SessionEndedHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_request_type("SessionEndedRequest")(handler_input)

    def handle(self, handler_input):
        return handler_input.response_builder.response


class CatchAllExceptionHandler(AbstractExceptionHandler):
    def can_handle(self, handler_input, exception):
        return True

    def handle(self, handler_input, exception):
        logger.error(exception, exc_info=True)
        text = "センサー情報の取得に失敗しました。もう一度お試しください。"
        return handler_input.response_builder.speak(text).response


sb = SkillBuilder()
sb.add_request_handler(ShowSensorsHandler())
sb.add_request_handler(HelpHandler())
sb.add_request_handler(StopHandler())
sb.add_request_handler(FallbackHandler())
sb.add_request_handler(SessionEndedHandler())
sb.add_exception_handler(CatchAllExceptionHandler())

lambda_handler = sb.lambda_handler()
