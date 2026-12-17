# hs_freenect2: the C ABI over libfreenect2 that hyperspace/kinect2.py loads.
# tools/build_freenect2.sh builds libfreenect2 and this together into out/.
cmake_minimum_required(VERSION 3.16)
project(hs_freenect2 CXX)

set(CMAKE_CXX_STANDARD 11)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

find_package(freenect2 REQUIRED)

add_library(hs_freenect2 SHARED hs_freenect2.cpp)
target_include_directories(hs_freenect2 PRIVATE ${freenect2_INCLUDE_DIRS} ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(hs_freenect2 PRIVATE ${freenect2_LIBRARIES})
# the GLFW libfreenect2's OpenGL support links, so the shim can set its init hints
find_package(glfw3 CONFIG QUIET)
if(glfw3_FOUND)
  target_compile_definitions(hs_freenect2 PRIVATE HS_F2_GLFW)
  target_link_libraries(hs_freenect2 PRIVATE glfw)
endif()
# found beside libfreenect2 wherever out/ is moved
if(APPLE)
  set_target_properties(hs_freenect2 PROPERTIES INSTALL_RPATH "@loader_path")
else()
  set_target_properties(hs_freenect2 PROPERTIES INSTALL_RPATH "$ORIGIN")
endif()
install(TARGETS hs_freenect2 LIBRARY DESTINATION lib)
install(FILES hs_freenect2.h DESTINATION include)
