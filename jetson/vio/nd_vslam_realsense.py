# Based on isaac_ros_vslam_realsense.py from github.com/bandofpv/VSLAM-UAV (itself NVIDIA's example,
# Apache-2.0, Copyright (c) 2021-2024 NVIDIA CORPORATION & AFFILIATES).
#
# Changed for the thesis (stage 6b / 7, NOT YET TESTED ON THE DRONE): the same camera must also give the mission its
# colour picture (VLM) and depth (guard), because only one process can own the D435i. Colour and depth are therefore
# switched on here, and nd_bridge.py, started below, hands them on to the flight program outside the container, together
# with the VIO's positions (shared memory and UDP, no ROS outside the container):
#     /camera/color/image_raw (+ camera_info)       colour, 1280x720 at 6 fps: the VLM takes one picture every ~5 s
#     /camera/depth/image_rect_raw (+ camera_info)  depth, same profile as the infrared images (shared stereo module)
# The IR dot projector stays OFF as in Bernas's set-up (it disturbs the visual odometry); stage 3 measures how much
# depth the guard loses without it. To check on day one: VSLAM still at >= 30 Hz (`ros2 topic hz
# /visual_slam/tracking/vo_pose_covariance`), CPU load, USB bandwidth. If not, go back to Bernas's file (infrared and
# IMU only) and lower the colour rate.
#
# 26 Dec 2026, so that the VIO copes with the VLM on the same GPU (reasons: docs/PLAN.md, "VIO and VLM"):
#   ND_VIO_FPS (30, 60 or 90; default 60)   Bernas uses 90. Fewer pictures = less GPU work and more time per picture;
#       NVIDIA's staff advise 30 with IMU fusion (forum topic 335063: at 90 there are only ~2 IMU samples per picture);
#       PX4 wants at least 30 poses/s, so 60 leaves room to lose some.
#   enable_localization_n_mapping False     only the odometry: no map that grows in the 8 GB, no loop closures. PX4 gets
#       vo_pose, which never used the map.
#   imu_qos_depth 100                       while a picture is processed the node takes no IMU messages; its queue holds 10
#       (50 ms at 200 Hz, isaac_ros_common qos.cpp, release-3.2). A picture that takes longer loses IMU samples, and
#       others saw the odometry run away then WITHOUT reporting lost tracking. 100 = 0.5 s.
#
# Licensed under the Apache License, Version 2.0 (http://www.apache.org/licenses/LICENSE-2.0).
import os

import launch
from launch.actions import ExecuteProcess
from launch_ros.actions import ComposableNodeContainer, Node
from launch_ros.descriptions import ComposableNode


FPS = int(os.environ.get('ND_VIO_FPS', '60'))
if FPS not in (30, 60, 90):
    raise SystemExit(f'ND_VIO_FPS={FPS}: the D435i offers 30, 60 or 90 at 640x360')


def generate_launch_description():
    realsense_camera_node = Node(
        name='camera',
        namespace='camera',
        package='realsense2_camera',
        executable='realsense2_camera_node',
        parameters=[{
            'enable_infra1': True,
            'enable_infra2': True,
            'enable_color': True,                        # thesis: VLM picture
            # The driver in the Isaac ROS 3.2 image (realsense-ros 4.51.1-isaac) calls this rgb_camera.profile; the
            # newer name rgb_camera.color_profile is silently ignored there (checked in its source, 22 Dec 2026).
            'rgb_camera.profile': '1280x720x6',          # thesis (15 until 26 Dec 2026: three times the USB traffic for nothing)
            'enable_depth': True,                        # thesis: guard and 3-D goal
            'align_depth.enable': False,                 # aligning at 90 Hz costs too much CPU; the mission maps by ray
            'depth_module.emitter_enabled': 0,
            'depth_module.profile': f'640x360x{FPS}',
            'enable_gyro': True,
            'enable_accel': True,
            'gyro_fps': 200,
            'accel_fps': 200,
            'unite_imu_method': 2
        }],
    )

    visual_slam_node = ComposableNode(
        name='visual_slam_node',
        package='isaac_ros_visual_slam',
        plugin='nvidia::isaac_ros::visual_slam::VisualSlamNode',
        parameters=[{
            'enable_image_denoising': False,
            'rectified_images': True,
            'enable_imu_fusion': True,
            # IMU noise from Bernas's file; replace with your own Allan-variance values (README, stage 6)
            'gyro_noise_density': 0.000244,
            'gyro_random_walk': 0.000019393,
            'accel_noise_density': 0.001862,
            'accel_random_walk': 0.003,
            'calibration_frequency': 200.0,
            'image_jitter_threshold_ms': 2000.0 / FPS + 1.0,  # two pictures, as Bernas's 22 ms at 90 fps
            'enable_localization_n_mapping': False,      # thesis: odometry only
            'imu_qos_depth': 100,                        # thesis: 0.5 s of IMU messages instead of 50 ms
            'base_frame': 'camera_link',
            'imu_frame': 'camera_gyro_optical_frame',
            'enable_slam_visualization': False,          # thesis: no RViz on the drone
            'enable_landmarks_view': False,
            'enable_observations_view': False,
            'camera_optical_frames': [
                'camera_infra1_optical_frame',
                'camera_infra2_optical_frame',
            ],
        }],
        remappings=[
            ('visual_slam/image_0', 'camera/infra1/image_rect_raw'),
            ('visual_slam/camera_info_0', 'camera/infra1/camera_info'),
            ('visual_slam/image_1', 'camera/infra2/image_rect_raw'),
            ('visual_slam/camera_info_1', 'camera/infra2/camera_info'),
            ('visual_slam/imu', 'camera/imu'),
        ],
    )

    visual_slam_launch_container = ComposableNodeContainer(
        name='visual_slam_launch_container',
        namespace='',
        package='rclcpp_components',
        executable='component_container',
        composable_node_descriptions=[visual_slam_node],
        output='screen',
    )

    # thesis: pictures and positions to the flight program; if it dies, it is started again after a second
    bridge = ExecuteProcess(
        cmd=['python3', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'nd_bridge.py')],
        output='screen', respawn=True, respawn_delay=1.0)

    return launch.LaunchDescription([visual_slam_launch_container, realsense_camera_node, bridge])
