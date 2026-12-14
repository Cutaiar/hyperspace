# The spike's two C++ clients. Needs libzmq and cppzmq, grpc++ with protoc and
# grpc_cpp_plugin, and nlohmann-json, found through pkg-config.
cmake_minimum_required(VERSION 3.16)
project(transport_spike_clients CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

find_package(PkgConfig REQUIRED)
pkg_check_modules(ZMQ REQUIRED IMPORTED_TARGET libzmq)
pkg_check_modules(GRPCPP REQUIRED IMPORTED_TARGET grpc++ protobuf)
find_package(nlohmann_json REQUIRED)
find_program(PROTOC protoc REQUIRED)
find_program(GRPC_CPP_PLUGIN grpc_cpp_plugin REQUIRED)

add_executable(zmq_client zmq_client.cpp)
target_link_libraries(zmq_client PkgConfig::ZMQ nlohmann_json::nlohmann_json)

set(PROTO ${CMAKE_CURRENT_SOURCE_DIR}/../control.proto)
set(GEN ${CMAKE_CURRENT_BINARY_DIR})
add_custom_command(
  OUTPUT ${GEN}/control.pb.cc ${GEN}/control.pb.h ${GEN}/control.grpc.pb.cc ${GEN}/control.grpc.pb.h
  COMMAND ${PROTOC} -I${CMAKE_CURRENT_SOURCE_DIR}/.. --cpp_out=${GEN} --grpc_out=${GEN}
          --plugin=protoc-gen-grpc=${GRPC_CPP_PLUGIN} ${PROTO}
  DEPENDS ${PROTO})
add_executable(grpc_client grpc_client.cpp ${GEN}/control.pb.cc ${GEN}/control.grpc.pb.cc)
target_include_directories(grpc_client PRIVATE ${GEN})
target_link_libraries(grpc_client PkgConfig::GRPCPP nlohmann_json::nlohmann_json)
