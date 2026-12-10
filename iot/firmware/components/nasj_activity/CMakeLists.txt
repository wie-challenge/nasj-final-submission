set(EMBEDDED_ROOT "${CMAKE_CURRENT_LIST_DIR}/../../../embedded")

idf_component_register(
    SRCS
        "${EMBEDDED_ROOT}/src/activity_features.cpp"
        "${EMBEDDED_ROOT}/src/activity_classifier.cpp"
    INCLUDE_DIRS
        "${EMBEDDED_ROOT}/include"
        "${EMBEDDED_ROOT}/models"
)

target_compile_options(${COMPONENT_LIB} PRIVATE -std=c++17 -Wall -Wextra -Werror)
