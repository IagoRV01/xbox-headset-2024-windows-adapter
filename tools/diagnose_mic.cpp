#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <initguid.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <endpointvolume.h>
#include <functiondiscoverykeys_devpkey.h>
#include <propsys.h>
#include <iostream>
#include <iomanip>
#include <vector>
#include <cmath>
#include <string>

static std::wstring get_prop_str(IPropertyStore *s, const PROPERTYKEY &k) {
    PROPVARIANT pv; PropVariantInit(&pv);
    std::wstring out = L"(none)";
    if (SUCCEEDED(s->GetValue(k, &pv)) && pv.vt == VT_LPWSTR && pv.pwszVal) out = pv.pwszVal;
    PropVariantClear(&pv);
    return out;
}

static void dump_device(IMMDevice *dev, const char *tag) {
    IPropertyStore *store = nullptr;
    if (FAILED(dev->OpenPropertyStore(STGM_READ, &store))) return;
    LPWSTR id = nullptr; dev->GetId(&id);
    std::wcout << L"[" << tag << L"] " << get_prop_str(store, PKEY_Device_FriendlyName) << L" | ID=" << (id ? id : L"") << L"\n";
    if (id) CoTaskMemFree(id);

    PROPVARIANT pv; PropVariantInit(&pv);
    if (SUCCEEDED(store->GetValue(PKEY_AudioEngine_DeviceFormat, &pv)) && pv.vt == VT_BLOB && pv.blob.cbSize >= sizeof(WAVEFORMATEX)) {
        auto *w = reinterpret_cast<const WAVEFORMATEX*>(pv.blob.pBlobData);
        std::cout << "  DeviceFormat (Hardware/Shared): " << w->nSamplesPerSec << " Hz, " << w->nChannels
                  << " ch, " << w->wBitsPerSample << "-bit, tag=0x" << std::hex << w->wFormatTag << std::dec << "\n";
    }
    PropVariantClear(&pv);

    IAudioEndpointVolume *vol = nullptr;
    if (SUCCEEDED(dev->Activate(__uuidof(IAudioEndpointVolume), CLSCTX_ALL, nullptr, reinterpret_cast<void**>(&vol)))) {
        float scalar = 0; BOOL muted = FALSE;
        vol->GetMasterVolumeLevelScalar(&scalar);
        vol->GetMute(&muted);
        std::cout << "  Volume=" << int(scalar * 100) << "% Muted=" << muted << "\n";
        vol->Release();
    }

    IAudioClient *cli = nullptr;
    if (SUCCEEDED(dev->Activate(__uuidof(IAudioClient), CLSCTX_ALL, nullptr, reinterpret_cast<void**>(&cli)))) {
        WAVEFORMATEX *mix = nullptr;
        if (SUCCEEDED(cli->GetMixFormat(&mix))) {
            std::cout << "  MixFormat: " << mix->nSamplesPerSec << " Hz, " << mix->nChannels << " ch, " << mix->wBitsPerSample << "-bit\n";
            CoTaskMemFree(mix);
        }
        // Check if native 24kHz 1ch 16-bit is supported in exclusive/shared
        WAVEFORMATEX f24{WAVE_FORMAT_PCM, 1, 24000, 48000, 2, 16, 0};
        WAVEFORMATEX *closest = nullptr;
        HRESULT hr24 = cli->IsFormatSupported(AUDCLNT_SHAREMODE_SHARED, &f24, &closest);
        std::cout << "  Supports 24kHz 1ch 16-bit shared: hr=0x" << std::hex << hr24 << std::dec;
        if (closest) {
            std::cout << " (closest=" << closest->nSamplesPerSec << "Hz " << closest->nChannels << "ch " << closest->wBitsPerSample << "b)";
            CoTaskMemFree(closest);
        }
        std::cout << "\n";
        cli->Release();
    }
    store->Release();
}

int main(int argc, char **argv) {
    bool noWait = (argc > 1 && std::string(argv[1]) == "--nowait");
    CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    IMMDeviceEnumerator *en = nullptr;
    CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL, IID_PPV_ARGS(&en));

    IMMDevice *defOut = nullptr, *defIn = nullptr, *defCommIn = nullptr;
    if (SUCCEEDED(en->GetDefaultAudioEndpoint(eRender, eConsole, &defOut))) { dump_device(defOut, "DEFAULT_RENDER"); defOut->Release(); }
    if (SUCCEEDED(en->GetDefaultAudioEndpoint(eCapture, eConsole, &defIn))) { dump_device(defIn, "DEFAULT_CAPTURE_CONSOLE"); defIn->Release(); }
    if (SUCCEEDED(en->GetDefaultAudioEndpoint(eCapture, eCommunications, &defCommIn))) { dump_device(defCommIn, "DEFAULT_CAPTURE_COMM"); defCommIn->Release(); }

    std::cout << "\n=== ALL ACTIVE XBOX CAPTURE ENDPOINTS ===\n";
    IMMDeviceCollection *col = nullptr;
    en->EnumAudioEndpoints(eCapture, DEVICE_STATE_ACTIVE, &col);
    UINT n = 0; col->GetCount(&n);
    IMMDevice *xboxMic = nullptr;
    for (UINT i = 0; i < n; ++i) {
        IMMDevice *d = nullptr; col->Item(i, &d);
        IPropertyStore *s = nullptr; d->OpenPropertyStore(STGM_READ, &s);
        auto name = get_prop_str(s, PKEY_Device_FriendlyName);
        s->Release();
        if (name.find(L"Xbox") != std::wstring::npos) {
            dump_device(d, "XBOX_CAPTURE");
            if (name.find(L"(Xbox Controller)") != std::wstring::npos) { xboxMic = d; xboxMic->AddRef(); }
        }
        d->Release();
    }
    col->Release();

    // Capture 2 seconds of Headset Microphone (Xbox Controller) in Shared + RAW mode and analyze signal health (no audio saved!)
    if (xboxMic) {
        auto run_capture = [&](const char *modeName, bool rawMode) {
            std::cout << "\n=== 2-SECOND LIVE MIC DSP DIAGNOSTIC [" << modeName << "] (NO AUDIO SAVED) ===\n";
            IAudioClient2 *cli2 = nullptr;
            HRESULT hr = xboxMic->Activate(__uuidof(IAudioClient2), CLSCTX_ALL, nullptr, reinterpret_cast<void**>(&cli2));
            if (FAILED(hr)) { std::cout << "  Activate IAudioClient2 failed: 0x" << std::hex << hr << std::dec << "\n"; return; }
            if (rawMode) {
                AudioClientProperties props{};
                props.cbSize = sizeof(props);
                props.bIsOffload = FALSE;
                props.eCategory = AudioCategory_Communications;
                props.Options = AUDCLNT_STREAMOPTIONS_RAW;
                HRESULT hSet = cli2->SetClientProperties(&props);
                std::cout << "  SetClientProperties(RAW): hr=0x" << std::hex << hSet << std::dec << "\n";
            }
            WAVEFORMATEX *mix = nullptr; cli2->GetMixFormat(&mix);
            HANDLE ev = CreateEventW(nullptr, FALSE, FALSE, nullptr);
            hr = cli2->Initialize(AUDCLNT_SHAREMODE_SHARED, AUDCLNT_STREAMFLAGS_EVENTCALLBACK, 1000000, 0, mix, nullptr);
            if (FAILED(hr)) { std::cout << "  Initialize failed: 0x" << std::hex << hr << std::dec << "\n"; CloseHandle(ev); CoTaskMemFree(mix); cli2->Release(); return; }
            cli2->SetEventHandle(ev);
            IAudioCaptureClient *cap = nullptr; cli2->GetService(IID_PPV_ARGS(&cap));
            cli2->Start();

            uint64_t totalFrames = 0, silentFlagPkts = 0, totalPkts = 0, zeroRuns = 0, clipped = 0, discontinuities = 0, largeJumps = 0, posGaps = 0;
            uint64_t expectedPos = 0, prevQpc = 0; bool havePos = false;
            double sumSq = 0.0, peak = 0.0;
            double diffInterior = 0.0, diff1ms = 0.0, diff8ms = 0.0, diffPkt = 0.0, diffDisc = 0.0;
            uint64_t cntInterior = 0, cnt1ms = 0, cnt8ms = 0, cntPkt = 0, cntDisc = 0;
            // Simple 1-pole LP/HP energy split at ~1 kHz and ~3 kHz for spectral tilt check (no audio saved!)
            double lp1 = 0.0, lp3 = 0.0, eLow = 0.0, eMid = 0.0, eHigh = 0.0;
            const double sr = double(mix->nSamplesPerSec);
            const double a1 = 1.0 - std::exp(-2.0 * 3.1415926535 * 1000.0 / sr);
            const double a3 = 1.0 - std::exp(-2.0 * 3.1415926535 * 3000.0 / sr);
            uint64_t sampleIdx = 0, lastJumpIdx = 0;
            int jumpLogged = 0;
            float prev = 0.0f;
            uint32_t consecZero = 0;
            std::vector<uint64_t> discMs;
            int logged = 0;
            uint64_t t0 = GetTickCount64();
            auto end = t0 + 3000;
            bool triggered = noWait;
            auto waitEnd = t0 + 8000;
            while (GetTickCount64() < (triggered ? end : waitEnd)) {
                WaitForSingleObject(ev, 50);
                UINT32 pkt = 0;
                while (SUCCEEDED(cap->GetNextPacketSize(&pkt)) && pkt > 0) {
                    BYTE *data = nullptr; UINT32 frames = 0; DWORD flags = 0; UINT64 devPos = 0, qpcPos = 0;
                    if (SUCCEEDED(cap->GetBuffer(&data, &frames, &flags, &devPos, &qpcPos))) {
                        const float *f = reinterpret_cast<const float*>(data);
                        if (!triggered) {
                            float mx = 0.0f;
                            for (UINT32 i = 0; i < frames; ++i) { float a = std::fabs(f[i * mix->nChannels]); if (a > mx) mx = a; }
                            if (mx < 0.015f) { cap->ReleaseBuffer(frames); continue; }
                            triggered = true;
                            t0 = GetTickCount64();
                            end = t0 + 3000;
                        }
                        ++totalPkts;
                        int64_t dPos = havePos ? int64_t(devPos) - int64_t(expectedPos) : 0;
                        int64_t dQpcUs = (havePos && qpcPos >= prevQpc) ? int64_t(qpcPos - prevQpc) / 10 : 0;
                        if (logged < 6) {
                            std::cout << "    pkt#" << totalPkts << " frames=" << frames << " devPos=" << devPos
                                      << " dPos=" << dPos << " dQpcUs=" << dQpcUs << " flags=0x" << std::hex << flags << std::dec << "\n";
                            ++logged;
                        }
                        if (havePos && devPos != expectedPos) ++posGaps;
                        expectedPos = devPos + frames;
                        prevQpc = qpcPos;
                        havePos = true;
                        const bool isDisc = (flags & AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY) != 0;
                        if (flags & AUDCLNT_BUFFERFLAGS_SILENT) ++silentFlagPkts;
                        if (isDisc) {
                            ++discontinuities;
                            if (discMs.size() < 20) discMs.push_back(GetTickCount64() - t0);
                        }
                        const uint64_t spm = mix->nSamplesPerSec / 1000;
                        for (UINT32 i = 0; i < frames; ++i) {
                            float v = f[i * mix->nChannels];
                            double x = double(v);
                            double a = std::fabs(x);
                            if (a > peak) peak = a;
                            if (a >= 0.99) ++clipped;
                            sumSq += x * x;
                            lp1 += a1 * (x - lp1);
                            lp3 += a3 * (x - lp3);
                            double mid = lp3 - lp1;
                            double hi = x - lp3;
                            eLow += lp1 * lp1; eMid += mid * mid; eHigh += hi * hi;
                            if (a < 1e-6) {
                                ++consecZero;
                                if (consecZero == spm) ++zeroRuns;
                            } else {
                                consecZero = 0;
                            }
                            double dv = std::fabs(x - double(prev));
                            if (sampleIdx > 0) {
                                if (i == 0) {
                                    diffPkt += dv; ++cntPkt;
                                    if (isDisc) { diffDisc += dv; ++cntDisc; }
                                }
                                if (sampleIdx % (spm * 8) == 0) { diff8ms += dv; ++cnt8ms; }
                                else if (sampleIdx % spm == 0) { diff1ms += dv; ++cnt1ms; }
                                else { diffInterior += dv; ++cntInterior; }
                            }
                            if (dv > 0.25) {
                                ++largeJumps;
                                if (jumpLogged < 25) {
                                    std::cout << "    JUMP idx=" << sampleIdx
                                              << " dIdx=" << (lastJumpIdx ? sampleIdx - lastJumpIdx : 0)
                                              << " mod24=" << (sampleIdx % 24)
                                              << " mod192=" << (sampleIdx % 192)
                                              << " pktOff=" << i
                                              << " disc=" << (isDisc ? 1 : 0)
                                              << " val=" << std::fixed << std::setprecision(3) << prev << "->" << v << "\n";
                                    ++jumpLogged;
                                }
                                lastJumpIdx = sampleIdx;
                            }
                            prev = v;
                            ++sampleIdx;
                        }
                        totalFrames += frames;
                        cap->ReleaseBuffer(frames);
                    }
                }
            }
            cli2->Stop();
            CloseHandle(ev);
            double rms = totalFrames ? std::sqrt(sumSq / double(totalFrames)) : 0.0;
            std::cout << "  frames=" << totalFrames << " pkts=" << totalPkts
                      << " discontinuities=" << discontinuities << " posGaps=" << posGaps
                      << " silentFlagPkts=" << silentFlagPkts
                      << " zeroDropouts(>=1ms)=" << zeroRuns << " largeJumps(>0.25)=" << largeJumps
                      << " clipped=" << clipped << " rms=" << std::fixed << std::setprecision(5) << rms
                      << " peak=" << peak << "\n";
            if (cntInterior && cnt1ms && cnt8ms) {
                std::cout << "  mean|dv|: interior=" << std::setprecision(6) << (diffInterior / cntInterior)
                          << " 1ms_bnd=" << (diff1ms / cnt1ms)
                          << " 8ms_bnd=" << (diff8ms / cnt8ms)
                          << " 10ms_pkt=" << (cntPkt ? diffPkt / cntPkt : 0.0)
                          << " disc_pkt=" << (cntDisc ? diffDisc / cntDisc : 0.0) << "\n";
            }
            double eTot = eLow + eMid + eHigh;
            if (eTot > 1e-12) {
                std::cout << "  spectrum: <1kHz=" << std::setprecision(1) << (100.0 * eLow / eTot)
                          << "%  1-3kHz=" << (100.0 * eMid / eTot)
                          << "%  >3kHz=" << (100.0 * eHigh / eTot) << "%\n";
            }
            if (!discMs.empty()) {
                std::cout << "  disc_at_ms:";
                for (auto m : discMs) std::cout << " " << m;
                std::cout << "\n";
            }
            CoTaskMemFree(mix);
            cap->Release(); cli2->Release();
        };
        run_capture("SHARED_RAW_NO_APO", true);
        xboxMic->Release();
    }

    en->Release();
    CoUninitialize();
    return 0;
}
