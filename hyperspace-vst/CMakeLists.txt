cmake_minimum_required(VERSION 3.22)

if(APPLE)
  set(CMAKE_OSX_DEPLOYMENT_TARGET "11.0" CACHE STRING "")
endif()

project(HyperspaceVST VERSION 0.1.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "" FORCE)
endif()

option(HYPERSPACE_INSTALL "Copy the built plugin into this user's plugin folders" OFF)
option(HYPERSPACE_RIG "Build the command-line rig the tests drive" ON)

include(FetchContent)
FetchContent_Declare(juce
  GIT_REPOSITORY https://github.com/juce-framework/JUCE.git
  GIT_TAG ae9ad0d7bc5f7a96d11c69b23c1560132aadb99a) # 9.0.7
FetchContent_Declare(zeromq
  GIT_REPOSITORY https://github.com/zeromq/libzmq.git
  GIT_TAG 622fc6dde99ee172ebaa9c8628d85a7a1995a21d) # 4.3.5

foreach(off BUILD_SHARED BUILD_TESTS ZMQ_BUILD_TESTS WITH_PERF_TOOL WITH_DOCS WITH_LIBSODIUM
            ENABLE_CURVE ENABLE_CPACK ENABLE_PRECOMPILED WITH_TLS ENABLE_WS)
  set(${off} OFF CACHE BOOL "" FORCE)
endforeach()
set(BUILD_STATIC ON CACHE BOOL "" FORCE)
set(CMAKE_POLICY_VERSION_MINIMUM 3.5) # libzmq asks for less than newer CMakes take

FetchContent_MakeAvailable(juce zeromq)

set(formats VST3)
if(APPLE)
  list(APPEND formats AU)
endif()

juce_add_plugin(Hyperspace
  PRODUCT_NAME "Hyperspace"
  COMPANY_NAME "Hyperspace"
  BUNDLE_ID io.cutaiar.hyperspace.vst
  PLUGIN_MANUFACTURER_CODE Hysp
  PLUGIN_CODE Hvst
  FORMATS ${formats}
  IS_SYNTH FALSE
  NEEDS_MIDI_INPUT FALSE
  NEEDS_MIDI_OUTPUT FALSE
  EDITOR_WANTS_KEYBOARD_FOCUS TRUE
  VST3_CATEGORIES Fx Tools
  AU_MAIN_TYPE kAudioUnitType_Effect
  COPY_PLUGIN_AFTER_BUILD ${HYPERSPACE_INSTALL})

target_sources(Hyperspace PRIVATE
  src/PatchSet.cpp
  src/EngineLink.cpp
  src/Processor.cpp
  src/Editor.cpp)
target_include_directories(Hyperspace PUBLIC src)
target_compile_definitions(Hyperspace PUBLIC
  JUCE_WEB_BROWSER=0
  JUCE_USE_CURL=0
  JUCE_VST3_CAN_REPLACE_VST2=0
  JUCE_DISPLAY_SPLASH_SCREEN=0)
target_link_libraries(Hyperspace
  PRIVATE juce::juce_audio_processors juce::juce_gui_basics libzmq-static
  PUBLIC juce::juce_recommended_config_flags juce::juce_recommended_warning_flags)

if(HYPERSPACE_RIG)
  juce_add_console_app(hsvst_rig PRODUCT_NAME "hsvst_rig")
  target_sources(hsvst_rig PRIVATE tests/rig.cpp)
  target_link_libraries(hsvst_rig PRIVATE Hyperspace)
  target_include_directories(hsvst_rig PRIVATE
    $<TARGET_PROPERTY:Hyperspace,INCLUDE_DIRECTORIES>)
endif()
