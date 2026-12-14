# Xbox Wireless Headset 2.ª Gen (2024) + Xbox Wireless Adapter en Windows 11

Solución **100 % reversible, sin Bluetooth y sin desactivar Secure Boot** para usar los **Xbox Wireless Headset de 2.ª generación (octubre de 2024, `VID_045E&PID_0B32`)** con el **adaptador USB oficial Xbox Wireless Adapter for Windows** (1.ª generación `045E:02E6`, 2.ª generación Slim `045E:02FE`, y radios integradas `02F9` / `091E`) en **Windows 11 (incluido 24H2 / 26H2 x64)**.

- **Audio estéreo de alta calidad**: **48 kHz, 16-bit, 2 canales** (sin degradación Bluetooth Hands-Free).
- **Micrófono simultáneo full-duplex**: **24 kHz, 16-bit, mono** en paralelo con el audio estéreo.
- **Baja latencia sobre radio propietaria Xbox Wireless (MT7612U 5 GHz / 2,4 GHz)** con planificación **MMCSS Pro Audio (`P3`)**.
- **Sin flashear firmware persistente**: el firmware oficial del adaptador (`FW_ACC_00U.bin`) se carga exclusivamente en **SRAM volátil** del MT7612U. Nunca se modifica la memoria flash del adaptador ni de los auriculares.
- **Reversible en 1 clic**: guarda una copia íntegra de tu controlador original de Microsoft (`mt7612US.sys` + registro) y permite restaurarlo cuando quieras.

> **English TL;DR**: Download the prebuilt ZIP from [Releases](../../releases), unzip it, plug in your Xbox Wireless Adapter (`02E6`/`02FE`/`02F9`/`091E`), run `1-Instalar-Admin.cmd` once (backs up Microsoft's driver, installs signed `usbip-win2`, binds `WinUSB`, optional auto-start), then run `2-Iniciar-Puente.cmd` and power on your 2024 Xbox Wireless Headset. Run `4-Restaurar-Driver-Microsoft-Admin.cmd` anytime to fully revert.

---

## Instalación rápida (3 pasos, sin compilar nada)

### Requisitos previos
- **Windows 11 x64** (probado en Windows 11 Pro 26H2 Build 26300).
- **Adaptador USB oficial Xbox Wireless Adapter** (`045E:02E6` Gen 1 o `045E:02FE` Gen 2 Slim) enchufado directamente a un **puerto USB trasero de la placa base** (conectado a la CPU).
- **Xbox Wireless Headset 2.ª generación (2024, `045E:0B32`)**.
- *(Opcional)* Solo si quieres compilar desde código fuente en lugar de usar el ZIP de Releases: Visual Studio 2022 Build Tools con carga de trabajo C++.

### Paso 1 — Descargar y descomprimir
1. Ve a la sección **[Releases](../../releases)** de este repositorio y descarga el archivo **`xbox-headset-2024-windows-adapter-v1.0.0-win64.zip`**.
2. Descomprímelo en una carpeta permanente (por ejemplo `C:\XboxHeadsetBridge\`). **No borres esa carpeta** después de instalar, porque contiene el puente y la copia de seguridad de tu driver original de Microsoft.

### Paso 2 — Instalar una sola vez (reversible)
1. Con el adaptador USB Xbox Wireless **conectado**, haz doble clic en **`1-Instalar-Admin.cmd`** y acepta el aviso de Administrador (UAC).
2. El instalador hará automáticamente todo esto:
   - Exporta una copia de seguridad verificada de tu driver original de Microsoft (`mt7612US.sys`, `.inf`, `.cat` y registro) en `solution\work\driver-backup\`.
   - Extrae y verifica por SHA-256 el firmware RAM oficial desde tu propio Windows (`FW_ACC_00U.bin`).
   - Instala el cliente virtual firmado **`usbip-win2`** (sin desactivar Secure Boot ni HVCI).
   - Enlaza el adaptador USB al controlador nativo **WinUSB** de Microsoft.
   - Al final te preguntará si deseas **activar el inicio automático al encender Windows (`S/N`)**.
3. Si el instalador te indica `ReconnectRequired=True`, **desenchufa el adaptador USB 5 segundos y vuélvelo a conectar** en el mismo puerto trasero.

### Paso 3 — Iniciar y emparejar los auriculares
1. Haz doble clic en **`2-Iniciar-Puente.cmd`** *(si activaste el autoarranque en el Paso 2, en los próximos reinicios de Windows arrancará solo)*.
2. **Primer emparejamiento**:
   - Pulsa el botón de sincronización del adaptador USB (el LED empezará a parpadear).
   - Mantén pulsado el botón de encendido de los auriculares **4 segundos** hasta que parpadee rápido.
3. En unos segundos Windows creará automáticamente dos dispositivos nativos de audio:
   - **Salida (estéreo 48 kHz)**: **`Headphones (Xbox Controller)`**
   - **Entrada (micrófono 24 kHz)**: **`Headset Microphone (Xbox Controller)`**

---

## ¿Se queda instalado permanentemente o hay que repetirlo cada vez?

- **Solo se instala UNA vez**: el enlace `WinUSB`, el driver virtual `usbip-win2` y el firmware RAM local quedan instalados de forma permanente aunque reinicies el PC.
- **Al reiniciar Windows**, lo único que necesita estar ejecutándose en segundo plano es el proceso ligero `xone-background.exe`:
  - Si elegiste **`S`** en *inicio automático* durante `1-Instalar-Admin.cmd` (o ejecutas `Manage-XboxHeadsetBridge.ps1 -Action InstallAutoStart`), **no tendrás que volver a tocar nada**: enciendes el PC, enciendes los auriculares y se conectan solos.
  - Si prefieres arrancarlo manualmente cuando juegues, solo haces doble clic en **`2-Iniciar-Puente.cmd`** (y **`3-Detener-Puente.cmd`** para pararlo).
- **Para volver al estado original de Microsoft en cualquier momento**: haz doble clic en **`4-Restaurar-Driver-Microsoft-Admin.cmd`**, desenchufa el adaptador 5 s y vuélvelo a conectar.

---

## Recomendaciones importantes para máxima calidad de audio y micrófono

1. **Desconecta el Bluetooth de los auriculares en este PC**: tener activo a la vez el perfil Bluetooth Hands-Free (`Headset (Xbox Wireless Headset)` a 8 kHz) puede hacer que Discord o Windows cambien al micrófono Bluetooth de baja calidad.
2. **Puerto USB e interferencias Wi-Fi 5 GHz**:
   - Usa un **puerto USB trasero directo a la CPU** (en algunas placas AMD, los puertos del chipset secundario provocan errores EP0 en el adaptador `02E6`).
   - El puente opera por defecto en el **canal 165 (5,825 GHz)** para evitar los canales típicos de Wi-Fi doméstico (36–64). Si tienes antenas Wi-Fi en el panel trasero del PC, un pequeño **cable alargador USB (30–100 cm)** para sacar el adaptador hacia la mesa mejora notablemente el alcance y evita microcortes.
3. **Ajustes recomendados en Windows 11 y Discord**:
   - En **Discord → Voz y vídeo**: selecciona **`Headphones (Xbox Controller)`** como salida y **`Headset Microphone (Xbox Controller)`** como entrada. Evita apilar **Mejoras de audio de Windows (`Voice Clarity`) + Krisp de Discord + aislamiento interno del auricular** si notas efecto "debajo del agua".
   - Si tu micrófono se corta ~1 s al hablar despacio, es la función **Silenciamiento automático (`Auto-Mute`)** del propio firmware del auricular: detén el puente, conecta el auricular por **USB-C**, abre la app **Accesorios de Xbox** → **Configurar** → **Silenciamiento automático → Bajo / Desactivado**, desconecta el USB-C y vuelve a iniciar el puente.

> **ADVERTENCIA DE SEGURIDAD DE FIRMWARE:**
> **Nunca actualices el firmware de los auriculares desde la app Accesorios de Xbox mientras estén conectados mediante este puente inalámbrico.** Detén siempre el puente (`3-Detener-Puente.cmd`) y conéctalos directamente por cable USB-C si necesitas actualizar su firmware.

---

## Adaptadores soportados

| Modelo | USB VID:PID | Archivo RAM local | SHA-256 oficial verificado |
|---|---|---|---|
| **Xbox Wireless Adapter Gen 1** | `045E:02E6` | `xone_dongle_02e6.bin` (`FW_ACC_00U.bin`) | `080ce4091e53a4ef3e5fe29939f51fd91f46d6a88be6d67eb6e99a5723b3a223` |
| **Xbox Wireless Adapter Gen 2 (Slim)** | `045E:02FE` | `xone_dongle_02fe.bin` (`FW_ACC_00U.bin`) | `48084d9fa53b9bb04358f3bb127b7495dc8f7bb0b3ca1437bd24ef2b6eabdf66` |
| Radio integrada (ASUS/Lenovo) | `045E:02F9` | `xone_dongle_02f9.bin` (`FW_ACC_CL.bin`) | `0023a7bae02974834500c665a281e25b1ba52c9226c84989f9084fa5ce591d9b` |
| Radio integrada (Surface Book 2) | `045E:091E` | `xone_dongle_091e.bin` (`FW_ACC_BR.bin`) | `e2710daf81e7b36d35985348f68a81d18bc537a2b0c508ffdfde6ac3eae1bad7` |

*Este repositorio **no redistribuye** ningún archivo propietario de Microsoft: el instalador extrae el firmware RAM desde tu propia instalación de Windows o el catálogo oficial de Microsoft.*

---

## Compilar desde código fuente (opcional)

Si clonaste el repositorio sin descargar los binarios precompilados de Releases (necesitas **Visual Studio 2022 Build Tools** con MSVC x64 y Windows SDK):

```powershell
# Compilar versión Release + ejecutar las 13 suites de pruebas unitarias
.\tools\Manage-XboxHeadsetBridge.ps1 -Action Build

# Instalar (PowerShell como Administrador)
.\tools\Manage-XboxHeadsetBridge.ps1 -Action Setup

# Activar arranque automático con Windows (opcional)
.\tools\Manage-XboxHeadsetBridge.ps1 -Action InstallAutoStart

# Iniciar manualmente
.\tools\Manage-XboxHeadsetBridge.ps1 -Action Start
```

---

## ¿Por qué falla el controlador oficial de Windows y qué arregla este proyecto?

1. **Causa raíz en Windows**: el controlador oficial `xboxgip.sys` + `devauthe.sys` solo implementa **GIP Auth v1/v2** en ruta inalámbrica. Los Xbox Wireless Headset 2024 (`045E:0B32`) responden con un Client Hello vacío anunciando **Auth v3** (`c2 00 02 00 04 02 03 00 00`), provocando un bucle infinito de desconexión en Windows, mientras que en Linux (`xone`/`xonedo`) funcionan porque el auricular anuncia el GUID de opt-out de autenticación en PC `{7a34ce77-7de2-45c6-8ca4-0042c08bd94a}` y acepta audio PCM full-duplex en texto plano.
2. **Mejoras específicas implementadas sobre la base `xone-windows-wireless`**:
   - **Soporte completo para `045E:02E6`** (validación SHA-256 por modelo, `WinUsb_ResetPipe` al inicializar, `IdlePowerEnabled=false` automático, corrección de `Save-TaskRegistryProperty` en `Switch-WinUSB.ps1`).
   - **Calidad de micrófono corregida**: deduplicación IEEE 802.11 (`Retry` + `TID`/`Sequence Control`) en `protocol.cpp`/`session.cpp`, filtrado de paquetes de audio GIP `0x60` duplicados, asignación de secuencia en entrega y búfer de *jitter* autocentrante de 8 ms sincronizado a `render_period()` en `usbip_native_core.cpp`.
   - **Herramientas incluidas en `tools/`**: gestor unificado (`Manage-XboxHeadsetBridge.ps1`), captura USBPcap + ETW (`Capture-WindowsPairing.ps1`), analizador comparativo Windows vs Linux `usbmon` (`analyze_gip_pcap.py`), monitor del dial de chat (`chat_dial_monitor.py`) y utilidades de verificación WASAPI (`verify_wasapi_duplex.cpp`, `diagnose_mic.cpp`).

Consulta el análisis técnico completo en [docs/INFORME-TECNICO.md](docs/INFORME-TECNICO.md).

---

## Licencia y agradecimientos

Distribuido bajo licencia **GPL-2.0-or-later** ([LICENSE](LICENSE)).

Basado en el trabajo de la comunidad open-source:
- [`Ktoto59/xone-windows-wireless`](https://github.com/Ktoto59/xone-windows-wireless) — base del puente C++20 WinUSB + USB/IP para Windows
- [`medusalix/xone`](https://github.com/medusalix/xone) y [`OpenGamingCollective/xonedo`](https://github.com/OpenGamingCollective/xonedo) — ingeniería inversa MT7612U y protocolo GIP
- [`medusalix/xow`](https://github.com/medusalix/xow) — referencia histórica de inicialización MT7612U
- [`sponge/xbox-headset-chat-dial`](https://github.com/sponge/xbox-headset-chat-dial) — decodificación del dial de mezcla juego/chat
- [`vadimgrn/usbip-win2`](https://github.com/vadimgrn/usbip-win2) — controlador USB/IP firmado para Windows (UDE)
