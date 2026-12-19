cmake_minimum_required(VERSION 3.19)
project(franka_calibration LANGUAGES CXX)

find_package(Franka 0.19 REQUIRED)
find_package(Threads REQUIRED)
set(ORBBEC_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../../../../../vendor/orbbec" CACHE PATH "Orbbec SDK installation")

foreach(reader IN ITEMS fr3_readonly fr3_timestamp_state)
  add_executable(${reader} "${reader}.cpp")
  target_compile_features(${reader} PRIVATE cxx_std_17)
  target_link_libraries(${reader} PRIVATE Franka::Franka)
endforeach()

foreach(reader IN ITEMS gemini_stream gemini305_stream)
  add_executable(${reader} "${reader}.cpp")
  target_compile_features(${reader} PRIVATE cxx_std_17)
  target_include_directories(${reader} PRIVATE "${ORBBEC_ROOT}/include")
  target_link_directories(${reader} PRIVATE "${ORBBEC_ROOT}/lib")
  target_link_libraries(${reader} PRIVATE OrbbecSDK Threads::Threads)
  set_target_properties(${reader} PROPERTIES BUILD_RPATH "${ORBBEC_ROOT}/lib")
endforeach()

