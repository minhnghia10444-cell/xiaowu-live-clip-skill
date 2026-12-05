---
name: live-clip-editor
description: 把本地直播回放剪成可发布的短视频。用于大冰的小屋口述、连麦、吉他弹唱等直播素材。支持 Whisper 离线转写、连续选段建议、SRT 字幕与竖屏 MP4 输出。适合处理指定原素材的切片作业。
---

# AI 自动直播切片

课程标签 **大冰的小屋**

1. 确认源文件、人物或节目、预期时长和发布约束。先区分 `speech`（故事、连麦）与 `song`（现场演唱）。
2. 用 `python3 clip.py analyze 回放.mp4 --model ggml-base.bin --mode speech --output 候选.json` 生成候选。已有完整原片字幕可用 `--subtitles 原片.srt`。候选是基于转写时间和语句起落计算的连续区间。
3. 实际带声回看。口述保留故事前因后果与自然停顿。歌曲保留连续现场原声、尾音及和弦，弹奏画面与声音同期。核对人物、歌词和字幕。按用户指定的范围工作，或在用户授权自动完成时选择经检查的候选。裁掉无关页面控件和评论区域。
4. 用 `python3 clip.py render 回放.mp4 --plan 候选.json --pick 1 --portrait --burn --output 成片.mp4` 导出。人工调整时以 `--start 12.4 --end 46.9` 替代 `--pick`，可同时传校对后的原片 SRT。导出后检查片头、结尾、音轨和字幕位置。
5. 提交可播放 MP4、SRT 和原片起止点。需要封面及文案时接发布包流程。按任务约定使用发布页、截图或发布。

依赖 Python 3.10+，FFmpeg / FFprobe，烧录字幕需要 FFmpeg 的 libass 及系统中文字库。全自动转写另需要 `whisper-cli` 和本地多语模型。脚本参数以 `python3 clip.py analyze -h` 和 `python3 clip.py render -h` 为准。
