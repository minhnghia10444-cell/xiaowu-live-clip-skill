# AI 自动直播切片 Skill

**大冰的小屋** 课程作业

将此文件夹作为一个整体复制到 Codex 的 Skill 目录即可安装。重开会话后可说「用 live-clip-editor，把这段直播剪出一条竖屏切片」。也可按 `SKILL.md` 直接使用命令行。AI 转写在本机运行，候选按字幕时轴提出。视频保留现场音轨，适合做竖屏说话或弹唱片段。

- 自带字幕时，用 `--subtitles` 跳过模型。
- `--crop 宽:高:X:Y` 从源画面排除直播网页控件，`--portrait` 输出 1080×1920，`--burn` 烧录已存在的字幕。
- 导出的 SRT 从成片起点计时，方便后续修订。
- Whisper 模型见 [whisper.cpp 项目](https://github.com/ggml-org/whisper.cpp)，可执行文件名随版本不同，通过 `--whisper` 指定。
