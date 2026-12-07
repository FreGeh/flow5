cmake_minimum_required(VERSION 3.16)
project(BockCylinder LANGUAGES CXX)

# Use the same standalone C++20 / flow5-lib layout as PlaneRun1.
find_path(FLOW5_INCLUDE_DIR p3linanalysis.h
    HINTS "${CMAKE_CURRENT_SOURCE_DIR}/../../flow5-lib/api" PATH_SUFFIXES flow5)
find_library(FLOW5_LIBRARY NAMES flow5-lib)
if(NOT FLOW5_INCLUDE_DIR OR NOT FLOW5_LIBRARY)
    message(FATAL_ERROR "Set FLOW5_INCLUDE_DIR and FLOW5_LIBRARY to matching flow5 headers and library.")
endif()

add_executable(BockCylinder BockCylinder.cpp ContinuousGalerkin.cpp)
target_compile_features(BockCylinder PRIVATE cxx_std_20)
target_include_directories(BockCylinder PRIVATE "${FLOW5_INCLUDE_DIR}")
target_link_libraries(BockCylinder PRIVATE "${FLOW5_LIBRARY}")
