#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <functiondiscoverykeys_devpkey.h>
#include <propsys.h>
#include <iostream>
#include <iomanip>
#include <cmath>
#include <string>

static std::wstring get_name(IMMDevice *dev) {
    IPropertyStore *store = nullptr;
    if (FAILED(dev->OpenPropertyStore(STGM_READ, &store))) return L"(unknown)";
    PROPVARIANT pv; PropVariantInit(&pv);
    std::wstring name = L"(unknown)";
    if (SUCCEEDED(store->GetValue(PKEY_Device_FriendlyName, &pv)) && pv.vt == VT_LPWSTR && pv.pwszVal)
        name = pv.pwszVal;
    PropVariantClear(&pv);
    store->Release();
    return name;
}

static IMMDevice *find_xbox_controller_endpoint(IMMDeviceEnumerator *en, EDataFlow flow) {
    IMMDeviceCollection *col = nullptr;
    if (FAILED(en->EnumAudioEndpoints(flow, DEVICE_STATE_ACTIVE, &col))) return nullptr;
    UINT count = 0; col->GetCount(&count);
    IMMDevice *found = nullptr;
    for (UINT i = 0; i < count; ++i) {
        IMMDevice *d = nullptr;
        if (SUCCEEDED(col->Item(i, &d))) {
            auto n = get_name(d);
            if (n.find(L"(Xbox Controller)") != std::wstring::npos) {
                found = d;
                break;
            }
            d->Release();
        }
    }
    col->Release();
    return found;
}

int main() {
    CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    IMMDeviceEnumerator *en = nullptr;
    if (FAILED(CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL, IID_PPV_ARGS(&en)))) {
        std::cerr << "MMDeviceEnumerator failed\n"; return 1;
    }

    IMMDevice *renderDev = find_xbox_controller_endpoint(en, eRender);
    IMMDevice *captureDev = find_xbox_controller_endpoint(en, eCapture);
    if (!renderDev || !captureDev) {
        std::cerr << "Missing active Xbox Controller endpoints: render=" << (renderDev != nullptr)
                  << " capture=" << (captureDev != nullptr) << "\n";
        return 2;
    }

    std::wcout << L"RENDER  : " << get_name(renderDev) << L"\n";
    std::wcout << L"CAPTURE : " << get_name(captureDev) << L"\n";

    IAudioClient *rCli = nullptr, *cCli = nullptr;
    renderDev->Activate(__uuidof(IAudioClient), CLSCTX_ALL, nullptr, reinterpret_cast<void**>(&rCli));
    captureDev->Activate(__uuidof(IAudioClient), CLSCTX_ALL, nullptr, reinterpret_cast<void**>(&cCli));

    WAVEFORMATEX *rFmt = nullptr, *cFmt = nullptr;
    rCli->GetMixFormat(&rFmt);
    cCli->GetMixFormat(&cFmt);

    std::cout << "RENDER  MixFormat: " << rFmt->nSamplesPerSec << " Hz, " << rFmt->nChannels << " ch, " << rFmt->wBitsPerSample << "-bit\n";
    std::cout << "CAPTURE MixFormat: " << cFmt->nSamplesPerSec << " Hz, " << cFmt->nChannels << " ch, " << cFmt->wBitsPerSample << "-bit\n";

    REFERENCE_TIME rDef = 0, rMin = 0, cDef = 0, cMin = 0;
    rCli->GetDevicePeriod(&rDef, &rMin);
    cCli->GetDevicePeriod(&cDef, &cMin);
    std::cout << "RENDER  Period: default=" << (rDef / 10000.0) << " ms, min=" << (rMin / 10000.0) << " ms\n";
    std::cout << "CAPTURE Period: default=" << (cDef / 10000.0) << " ms, min=" << (cMin / 10000.0) << " ms\n";

    // Open BOTH simultaneous shared-mode WASAPI streams for 1 second (silent render + live mic capture)
    HRESULT hrR = rCli->Initialize(AUDCLNT_SHAREMODE_SHARED, 0, 200000, 0, rFmt, nullptr);
    HRESULT hrC = cCli->Initialize(AUDCLNT_SHAREMODE_SHARED, 0, 200000, 0, cFmt, nullptr);
    std::cout << "Initialize Simultaneous Full-Duplex: render=0x" << std::hex << hrR << " capture=0x" << hrC << std::dec << "\n";

    if (SUCCEEDED(hrR) && SUCCEEDED(hrC)) {
        IAudioRenderClient *render = nullptr;
        IAudioCaptureClient *capture = nullptr;
        rCli->GetService(IID_PPV_ARGS(&render));
        cCli->GetService(IID_PPV_ARGS(&capture));

        UINT32 rBufFrames = 0; rCli->GetBufferSize(&rBufFrames);
        rCli->Start();
        cCli->Start();

        uint64_t renderedFrames = 0, capturedFrames = 0, capturedPackets = 0;
        double peakMic = 0.0;
        auto end = GetTickCount64() + 1000;
        while (GetTickCount64() < end) {
            UINT32 pad = 0;
            if (SUCCEEDED(rCli->GetCurrentPadding(&pad)) && rBufFrames > pad) {
                UINT32 avail = rBufFrames - pad;
                BYTE *data = nullptr;
                if (SUCCEEDED(render->GetBuffer(avail, &data))) {
                    render->ReleaseBuffer(avail, AUDCLNT_BUFFERFLAGS_SILENT);
                    renderedFrames += avail;
                }
            }
            UINT32 pktLen = 0;
            while (SUCCEEDED(capture->GetNextPacketSize(&pktLen)) && pktLen > 0) {
                BYTE *data = nullptr; UINT32 frames = 0; DWORD flags = 0;
                if (SUCCEEDED(capture->GetBuffer(&data, &frames, &flags, nullptr, nullptr))) {
                    if (!(flags & AUDCLNT_BUFFERFLAGS_SILENT) && cFmt->wBitsPerSample == 32) {
                        const float *f = reinterpret_cast<const float*>(data);
                        for (UINT32 i = 0; i < frames * cFmt->nChannels; ++i) {
                            double a = std::fabs(double(f[i]));
                            if (a > peakMic) peakMic = a;
                        }
                    }
                    capturedFrames += frames;
                    ++capturedPackets;
                    capture->ReleaseBuffer(frames);
                }
            }
            Sleep(5);
        }
        rCli->Stop();
        cCli->Stop();
        render->Release();
        capture->Release();
        std::cout << "FULL-DUPLEX 1s VERIFIED: rendered_frames=" << renderedFrames
                  << " captured_frames=" << capturedFrames << " mic_packets=" << capturedPackets
                  << " peak_mic_amp=" << std::fixed << std::setprecision(5) << peakMic << "\n";
    }

    CoTaskMemFree(rFmt); CoTaskMemFree(cFmt);
    rCli->Release(); cCli->Release();
    renderDev->Release(); captureDev->Release();
    en->Release();
    CoUninitialize();
    return (SUCCEEDED(hrR) && SUCCEEDED(hrC)) ? 0 : 3;
}
