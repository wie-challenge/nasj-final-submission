cmake_minimum_required(VERSION 3.16)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
set(COMPONENTS main nasj_activity nasj_motion)
project(nasj_wearable_firmware)
