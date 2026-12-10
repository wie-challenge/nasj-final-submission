idf_component_register(
    SRCS "app_main.cpp"
    INCLUDE_DIRS "."
    PRIV_REQUIRES nasj_motion nasj_activity esp_timer freertos
)

target_compile_options(${COMPONENT_LIB} PRIVATE -std=c++17 -Wall -Wextra -Werror)
