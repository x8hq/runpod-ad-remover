#!/bin/bash
# Started by the RunPod base image after SSH and JupyterLab.
nohup ad_marker 2>&1 | tee /ad_marker.log &
