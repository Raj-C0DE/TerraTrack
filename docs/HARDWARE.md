# Hardware installation and verification

## Before wiring

SIM7600G-H products are carrier-board products, not one universal pinout. Read the exact board's schematic/manual and verify:

- The board has a 3.3 V TTL UART and whether its IO is 3.3 V tolerant. Do not connect a raw 1.8 V UART to the UNO R4 without the board's specified level interface.
- The board's supply input and peak current capability. A SIM7600 transmit burst can require roughly 2 A peak depending on the carrier and network band. Use the board manufacturer's regulated supply, short low-resistance wiring, and adequate bulk capacitance.
- Which interface is selected (UART versus USB), the default baud rate, the PWRKEY behavior, and the antenna connectors.
- That the board is a GNSS-capable SIM7600G-H variant with a compatible active/passive GNSS antenna input. Cellular and GNSS antennas are not interchangeable unless the board explicitly says so.
- The firmware commands supported by that firmware revision: `AT+CGNSPWR`, `AT+CGNSINF`, `AT+NETOPEN`, `AT+HTTPSSL`, and `AT+HTTPACTION`. Test them in the modem's manual before final installation.

The sketch is intentionally configured for the common UART arrangement; the exact board manual takes precedence.

## Recommended signal wiring

| UNO R4 WiFi | MPU6050 breakout | SIM7600 carrier |
|---|---|---|
| 3V3 | VCC (only if the breakout specifies 3.3 V) | Do not use UNO 3V3 for modem power |
| GND | GND | Common signal ground |
| A4 / SDA | SDA | — |
| A5 / SCL | SCL | — |
| D0 / RX1 | — | TXD, through the required level interface |
| D1 / TX1 | — | RXD, through the required level interface |
| GND | — | GND |

Connect the SIM7600 board to its own regulated supply according to its manual. Connect the LTE antenna to the LTE connector and a suitable GNSS antenna to the GNSS connector. Insert an activated data SIM with PIN disabled, or provide the PIN handling needed by the carrier board.

## Arduino setup

1. Install Arduino IDE 2.x and select **Arduino UNO R4 WiFi**.
2. Install **Adafruit MPU6050** and **Adafruit Unified Sensor** from Library Manager. `Wire` and `EEPROM` are provided by the UNO R4 board package.
3. Open `firmware/TerraTrack_UNO_R4_SIM7600.ino`.
4. Edit only `API_BASE_URL`, `DEVICE_ID`, `DEVICE_API_KEY`, and `APN`. Use the deployed HTTPS origin with no trailing slash.
5. Compile for UNO R4 WiFi. Upload with the modem temporarily disconnected if the carrier board drives D0/D1 during reset.
6. Open Serial Monitor at 115200 baud. Keep the device still during the calibration message.

## Modem command smoke test

Before uploading the sketch, use a USB-UART adapter only if the carrier manual documents that interface and voltage. Confirm:

```text
AT                  -> OK
AT+CPIN?            -> READY
AT+CSQ              -> signal response
AT+CREG?            -> registered (stat 1 or 5)
AT+CGNSPWR=1        -> OK
AT+CGNSINF          -> GNSS response (after antenna view time)
```

The first GNSS fix can take several minutes with an unobstructed sky. A valid fix is required before an event is placed into the upload queue. Events wait in RAM for a limited GPS window; transmitted events are retained in UNO EEPROM until the API returns a successful 2xx response.
