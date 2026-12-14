# Informe Técnico: Xbox Wireless Headset 2.ª Gen (2024) + Xbox Wireless Adapter en Windows 11 Pro 26H2

## 1. Resumen ejecutivo

Se investigó y resolvió la incompatibilidad entre los **Xbox Wireless Headset de 2.ª generación (octubre de 2024, `VID_045E&PID_0B32`)** y el **adaptador USB oficial Xbox Wireless Adapter for Windows** (incluyendo el adaptador de 1.ª generación `VID_045E&PID_02E6` y el modelo Slim `045E:02FE`) en **Windows 11 Pro 26H2 (Build 26300 x64)**, logrando audio estéreo de **48 kHz** y micrófono simultáneo de **24 kHz** con baja latencia sobre el protocolo propietario Xbox Wireless (MT7612U) sin Bluetooth y de forma **100 % reversible**.

---

## 2. Análisis de proyectos de referencia y protocolo GIP

Se analizaron `medusalix/xone`, `OpenGamingCollective/xonedo`, `medusalix/xow`, `sponge/xbox-headset-chat-dial` y `Ktoto59/xone-windows-wireless`:

| Proyecto | Arquitectura | Clave técnica para el Headset 2024 (`045E:0B32`) |
|---|---|---|
| `xone` / `xonedo` | Kernel Linux (`mt76` + bus GIP + ALSA) | En `driver/headset.c` marca `got_authenticated = true` para headsets Microsoft y negocia `GIP_AUD_CTRL_FORMAT` (`0x08 0x02 0x09 0x10` = 24 kHz mic + 48 kHz estéreo) sin exigir Auth v3. |
| `xow` | Espacio de usuario Linux (`libusb`) | Referencia original del flujo de carga de firmware en SRAM MT7612U (`FW_ACC_00U.bin`). |
| `xbox-headset-chat-dial` | Espacio de usuario Linux (GIP `0x08/0x03`) | Documenta la trama de volumen/balance del dial izquierdo para mapear juego/chat al mezclador del SO. |
| `xone-windows-wireless` | Puente C++20 WinUSB + `usbip-win2` en Windows | Gestiona la radio MT7612U desde espacio de usuario con `WinUSB` y expone un dispositivo USB GIP virtual (`045E:0B32`) al controlador nativo `xboxgip.sys` + `usbaudio.sys` de Windows. |

---

## 3. Causa raíz de la falla en Windows 11 stock

1. **Firmware RAM del adaptador (`FW_ACC_00U.bin`) — NO es la causa**: el chip MediaTek MT7612U completa la asociación 802.11 propietaria y asigna WCID sin error.
2. **Identificación del dispositivo (`045E:0B32`) — Cambio de generación**: anuncia clase `Windows.Xbox.Input.Headset`, formatos PCM `in=0x09 (24 kHz mono)` / `out=0x10 (48 kHz estéreo)` y el GUID de interfaz `{7a34ce77-7de2-45c6-8ca4-0042c08bd94a}` (*PC auth opt-out*, wire `77ce347ae27dc6458ca40042c08bd94a`).
3. **Controlador inalámbrico de Windows (`xboxgip.sys` + `devauthe.sys`) — CAUSA RAÍZ**:
   - Windows envía **GIP Auth v1 Host Hello** (`0x06`, payload `41 00 01 00 2c 01 01 00 28...`).
   - El auricular 2024 responde con un **Client Hello vacío anunciando Auth v3** (`c2 00 02 00 04 02 03 00 00`).
   - `xboxgip.sys`/`devauthe.sys` en Windows PC no implementa Auth v3 y entra en un bucle de fallo/desconexión sin habilitar nunca los endpoints de audio.
   - En cambio, por **USB nativo** (o emulado vía `usbip-win2` con descriptores USB de `045E:0B32`), Windows enumera `xboxgip.sys` + `usbaudio.sys` sin exigir Auth v3 sobre RF y abre directamente el canal isócrono full-duplex (`EP 0x02` OUT 192 B/ms + `EP 0x82` IN 48 B/ms).

---

## 4. Parches y mejoras implementadas y verificadas en hardware real

### 4.1 Soporte completo para adaptador 1.ª gen (`045E:02E6`) y reversibilidad
- **Catálogo multi-modelo de firmware RAM**: validación SHA-256 por PID (`02E6`, `02FE`, `02F9`, `091E`) en `adapter_catalog.hpp`, `main.cpp`, `background_host.cpp`, `Import-Firmware.ps1`, `Setup-Helpers.ps1` y `Device-Config.ps1`.
- **Reinicio limpio de endpoints WinUSB**: `WinUsb_ResetPipe` sobre `0x04`, `0x84` y `0x85` en `winusb_transport.cpp` + `IdlePowerEnabled: false` para `02E6` para evitar auto-suspensión USB y bloqueos `Windows error 121` en reinicios en caliente.
- **Corrección de backup en `Switch-WinUSB.ps1`**: `Save-TaskRegistryProperty` devolvía un `Hashtable` en lugar de `[pscustomobject]`, haciendo fallar la validación en equipos limpios; corregido y verificado con respaldo íntegro de `mt7612US.sys` + registro.

### 4.2 Diagnóstico y solución de calidad del micrófono (de `4.568` pérdidas a `0`)
Durante pruebas en vivo se detectó que la salida estéreo de 48 kHz era limpia pero el micrófono sufría graves cortes/*popping*:
- **Hallazgo 1 — Retransmisiones 802.11 / GIP `0x60` duplicadas**: `045E:02E6` entregaba tramas 802.11 QoS Data retransmitidas (~6–10 % extra: `AudioRxPackets = 9.273` frente a `8.701` reales), inyectando bloques de 8 ms repetidos en `capture_` y desbordando la cola (`CaptureDroppedFrames = 4.568`).
  - **Fix**: deduplicación IEEE 802.11-2016 §10.3.2.11.2 (`FC Retry 0x0800` + `TID` + `Sequence Control`) en `protocol.cpp`/`session.cpp` + filtro secundario de secuencias GIP `0x60` repetidas en ventana de 64 ms.
- **Hallazgo 2 — Temporización de captura ISO IN**: asignar `capture_sequence_` en la entrega (`Core::pump`) y añadir un búfer de *jitter* autocentrante de **8 ms** sincronizado al periodo real medido del cristal del auricular (`render_period()`) en `usbip_native_core.cpp`, más aumento de profundidad del *mailbox* en `usbip_native_output.cpp`.
- **Resultado medido con `diagnose_mic.exe`**: `CaptureDroppedFrames = 0`, `CaptureConcealedFrames = 0`, `zeroDropouts(>=1ms) = 0`, `largeJumps(>0.25) = 0`, `posGaps = 0` y derivada continua en todas las fronteras (`interior = 0,00498`, `1 ms = 0,00517`, `8 ms = 0,00460`, `10 ms = 0,00492`).

### 4.3 Hallazgos de hardware USB y radiofrecuencia 5 GHz
- **Controladores xHCI**: en plataformas AMD, puertos de chipset secundario (`DEV_43EE`) presentaron fallos EP0 (`err=31/995/433`) con `045E:02E6`, mientras que el controlador xHCI nativo de CPU (`DEV_149C`, puertos traseros) operó sin errores.
- **Interferencia Wi-Fi 5 GHz**: operar en canal 44 adyacente a un punto de acceso Wi-Fi en canal 52 (80 MHz) generó 290 duplicados y 309 predicciones en 60 s; el canal 11 (2,4 GHz) generó 920 tramas ocultadas en 25 s; el **canal 165 (5,825 GHz UNII-3)** redujo las pérdidas a **`0`**.
- **Coexistencia Bluetooth / APO**: mantener desconectado el perfil Bluetooth Hands-Free (8 kHz) en el mismo PC y evitar apilar `VocaEffectPack` (Windows Voice Clarity) + Krisp + `Auto-Mute` del auricular evita el timbre robótico/"debajo del agua".

---

## 5. Verificación final (Release x64)

- **Pruebas unitarias (`Build-Appliance.cmd --release`)**: **13/13 suites + 41/41 tests de sesión en PASS** (`AudioTelemetryEnabled = false`, perfil MMCSS **`P3 Pro Audio`** aplicado en `MediaTx`, `Receiver84`, `Receiver85` y `Session`).
- **Verificación full-duplex simultánea (`verify_wasapi_duplex.exe`, canal `165`)**:
  - `RENDER`: `Headphones (Xbox Controller)` — **48.000 Hz, 2 ch, 32-bit** (periodo mín. **3 ms**)
  - `CAPTURE`: `Headset Microphone (Xbox Controller)` — **24.000 Hz, 1 ch, 32-bit** (periodo mín. **3 ms**)
  - `Initialize Simultaneous Full-Duplex`: `render=0x0, capture=0x0` (`rendered_frames=48576`, `captured_frames=23520`, `mic_packets=98`).
