@echo off
cd /d "%~dp0..\.."
echo === pulling the models for the quantisation and large-model tests
.venv\Scripts\python.exe day\jobs\pull_models.py qwen3-vl:4b-instruct-q8_0 qwen3-vl:4b-instruct-bf16 qwen3-vl:2b-instruct-q8_0 qwen3-vl:2b-instruct-bf16 qwen3-vl:8b-instruct-q8_0 qwen3-vl:8b-instruct-bf16 qwen3-vl:30b-a3b-instruct qwen3-vl:32b-instruct
echo === done
