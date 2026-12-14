// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <string_view>
#include <initializer_list>
#include <string>
#include <stdexcept>
namespace xone {
inline bool supported_adapter_instance(std::wstring_view instance) {
    constexpr std::wstring_view prefix=L"USB\\VID_045E&PID_";
    constexpr size_t separator=prefix.size()+4;
    if(instance.size()<=separator+1 || instance[separator]!=L'\\')return false;
    auto upper=[](wchar_t c){return c>=L'a' && c<=L'z'?static_cast<wchar_t>(c-L'a'+L'A'):c;};
    for(size_t i=0;i<prefix.size();++i)if(upper(instance[i])!=prefix[i])return false;
    bool known=false;
    for(auto pid:{std::wstring_view(L"02FE"),std::wstring_view(L"02E6"),std::wstring_view(L"02F9"),std::wstring_view(L"091E")}) {
        bool equal=true;for(size_t i=0;i<4;++i)if(upper(instance[prefix.size()+i])!=pid[i])equal=false;
        known=known || equal;
    }
    if(!known)return false;
    for(auto c:instance.substr(separator+1))if(!((c>=L'0' && c<=L'9') || (upper(c)>=L'A' && upper(c)<=L'Z') || c==L'&' || c==L'_' || c==L'-'))return false;
    return true;
}
inline std::wstring adapter_pid(std::wstring_view instance) {
    if(!supported_adapter_instance(instance))return {};
    std::wstring pid(4,L'\0');
    for(size_t i=0;i<4;++i){
        const wchar_t c=instance[17+i];
        pid[i]=(c>=L'a' && c<=L'z')?static_cast<wchar_t>(c-L'a'+L'A'):c;
    }
    return pid;
}
inline std::string_view adapter_firmware_sha256(std::wstring_view instance) {
    const auto pid=adapter_pid(instance);
    // Official Microsoft volatile RAM firmware hashes matching xone/xonedo firmware.sh
    if(pid==L"02E6")return "080ce4091e53a4ef3e5fe29939f51fd91f46d6a88be6d67eb6e99a5723b3a223";
    if(pid==L"02FE")return "48084d9fa53b9bb04358f3bb127b7495dc8f7bb0b3ca1437bd24ef2b6eabdf66";
    if(pid==L"02F9")return "0023a7bae02974834500c665a281e25b1ba52c9226c84989f9084fa5ce591d9b";
    if(pid==L"091E")return "e2710daf81e7b36d35985348f68a81d18bc537a2b0c508ffdfde6ac3eae1bad7";
    return {};
}
inline std::wstring_view adapter_firmware_filename(std::wstring_view instance) {
    const auto pid=adapter_pid(instance);
    if(pid==L"02E6")return L"xone_dongle_02e6.bin";
    if(pid==L"02FE")return L"xone_dongle_02fe.bin";
    if(pid==L"02F9")return L"xone_dongle_02f9.bin";
    if(pid==L"091E")return L"xone_dongle_091e.bin";
    return {};
}
inline std::wstring background_adapter_option(std::wstring_view argument){
    if(argument.empty())return {};
    if(!argument.starts_with(L"--instance "))throw std::runtime_error("Unknown background host option");
    argument.remove_prefix(11);
    if(argument.size()>=2 && argument.front()==L'"' && argument.back()==L'"'){argument.remove_prefix(1);argument.remove_suffix(1);}
    if(!supported_adapter_instance(argument))throw std::runtime_error("Invalid background adapter selection");
    return std::wstring(argument);
}
}
