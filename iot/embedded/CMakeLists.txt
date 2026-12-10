cmake_minimum_required(VERSION 3.16)
project(nasj_wellness_embedded LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_library(nasj_activity STATIC
    src/activity_features.cpp
    src/activity_classifier.cpp
)
target_include_directories(nasj_activity PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/include
    ${CMAKE_CURRENT_SOURCE_DIR}/models
)
target_compile_options(nasj_activity PRIVATE -Wall -Wextra -Werror -O2)

enable_testing()

add_executable(test_embedded tests/test_embedded.cpp)
target_link_libraries(test_embedded PRIVATE nasj_activity)
add_test(NAME embedded_unit_tests COMMAND test_embedded)

add_executable(parity_bench_cli tests/parity_bench_cli.cpp)
target_link_libraries(parity_bench_cli PRIVATE nasj_activity)
