set(NASJ_MOTION_SRCS
    "src/mpu6050.cpp"
    "src/motion_pipeline.cpp"
    "src/sensor_replay.cpp"
    "src/reminder_interface.cpp"
)

if(ESP_PLATFORM)
    list(APPEND NASJ_MOTION_SRCS "src/mpu6050_esp_idf.cpp")
    idf_component_register(
        SRCS ${NASJ_MOTION_SRCS}
        INCLUDE_DIRS "include"
        REQUIRES nasj_activity driver esp_timer
    )
    target_compile_options(${COMPONENT_LIB} PRIVATE -std=c++17 -Wall -Wextra -Werror)
endif()
