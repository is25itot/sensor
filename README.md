## 概要
SwitchBotのセンサーをAPI経由で取得するやつです  
Alexaスキルです。


## 構成
```mermaid
sequenceDiagram
    autonumber
    participant A as Alexa
    participant L as Lambda (Python)
    participant S as SwitchBot API
    participant APL as APL (RenderDocument)

    A->>L: スキル実行リクエスト
    par センサー情報取得
        L->>S: GET /v1.1/devices (センサー一覧)
        L->>S: GET /v1.1/devices/{id}/status (各センサーの値・並列)
    end
    S-->>L: センサーデータ返却
    L->>APL: RenderDocument レスポンス返却
    APL-->>A: 画面表示 + 音声で読み上げ
```


## 対応センサー
 - Meter(温湿度計)
 - Meter Plus(温湿度計プラス)
 - Meter Pro(温湿度計 Pro)
 - Meter Pro CO2(CO2センサー（温湿度計）)
 - Outdoor Meter(防水温湿度計)
 - Hub 2・3・4(ハブ2・ハブ3・ハブ4)
 - Weather Station
 - Contact
 - Motion
 - Presence
 - Water Leak Detector