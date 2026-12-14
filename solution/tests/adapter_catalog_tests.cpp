// SPDX-License-Identifier: GPL-2.0-or-later
#include "adapter_catalog.hpp"
#include <iostream>
#include <string>
int main(){
    for(auto pid:{L"02FE",L"02E6",L"02F9",L"091E"}) {
        const auto id=std::wstring(L"USB\\VID_045E&PID_")+pid+L"\\EXAMPLE-1&2";
        if(!xone::supported_adapter_instance(id))return 1;
        if(xone::adapter_pid(id)!=pid)return 8;
        if(xone::adapter_firmware_sha256(id).size()!=64)return 9;
        if(xone::adapter_firmware_filename(id).empty())return 10;
    }
    if(xone::adapter_firmware_sha256(L"USB\\VID_045E&PID_02E6\\000000000")!="080ce4091e53a4ef3e5fe29939f51fd91f46d6a88be6d67eb6e99a5723b3a223")return 11;
    if(xone::adapter_firmware_sha256(L"USB\\VID_045E&PID_02FE\\000000000")!="48084d9fa53b9bb04358f3bb127b7495dc8f7bb0b3ca1437bd24ef2b6eabdf66")return 12;
    if(!xone::adapter_firmware_sha256(L"USB\\VID_045E&PID_0000\\000000000").empty())return 13;
    if(!xone::supported_adapter_instance(L"usb\\vid_045e&pid_02fe\\example"))return 2;
    const std::wstring instance=L"USB\\VID_045E&PID_02FE\\EXAMPLE-1&2";
    if(xone::background_adapter_option(L"--instance \""+instance+L"\"")!=instance)return 4;
    if(xone::background_adapter_option(L"--instance "+instance)!=instance)return 5;
    if(!xone::background_adapter_option(L"").empty())return 6;
    for(const auto &bad:{L"--instance \""+instance,L"--instance \""+instance+L"\" extra",std::wstring(L"--unknown")}){
        bool rejected=false;try{xone::background_adapter_option(bad);}catch(const std::runtime_error &){rejected=true;}if(!rejected)return 7;
    }
    for(auto id:{L"",L"USB\\VID_045E&PID_02FE\\",L"USB\\VID_045E&PID_02FE&MI_00\\EXAMPLE",L"USB\\VID_045E&PID_0000\\EXAMPLE",L"USB\\VID_0000&PID_02FE\\EXAMPLE",L"USB\\VID_045E&PID_02FE\\EXAMPLE\\CHILD",L"USB\\VID_045E&PID_02FE\\EXAMPLE\n",L"USB\\VID_045E&PID_02FE\\EXAMPLE\""})if(xone::supported_adapter_instance(id))return 3;
    std::cout<<"PASS four adapter models, case folding and malformed-instance rejection\n";
}
