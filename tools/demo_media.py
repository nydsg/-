"""生成可播放的合成演示素材（不是真实校园视频），供 seed / e2e / 切片测试复用。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

DEMO_DIR = os.path.join(ROOT, 'uploads', 'demo_seed')
TEMP_DIR = os.path.join(ROOT, 'uploads', 'temp_video')

# title -> (sous-titre lines)
DEMO_SPECS = [
    ('图书馆的深夜', ['校园图书馆日常', '期末复习记录']),
    ('食堂阿姨的一天', ['食堂窗口打饭', '今天的番茄炒蛋']),
    ('社团纳新现场', ['社团纳新现场', '青春同行']),
    ('毕业季的操场', ['毕业季的操场', '三公里完成']),
    ('实验室安全演示', ['实验室安全演示', '佩戴护目镜']),
    ('元旦晚会彩排', ['元旦晚会彩排', '社团活动']),
]


def ensure_demo_media(force: bool = False) -> dict:
    """生成 6 条与标题对应的演示视频；已存在且非空则跳过。返回 title -> 绝对路径。"""
    from make_test_videos import make_video  # tools/ 下的生成器
    os.makedirs(DEMO_DIR, exist_ok=True)
    out = {}
    for i, (title, lines) in enumerate(DEMO_SPECS):
        path = os.path.join(DEMO_DIR, f'demo_{i + 1:02d}.mp4')
        if force or not os.path.isfile(path) or os.path.getsize(path) == 0:
            make_video(path, 'CAMPUS LIFE', lines)
        out[title] = path
    return out


def ensure_test_videos(force: bool = False) -> None:
    """确保 case_normal / case_spam / case_mixed 存在（切片与审核测试用）。"""
    needed = ['case_normal.mp4', 'case_spam.mp4', 'case_mixed.mp4']
    if force or any(not os.path.isfile(os.path.join(TEMP_DIR, n)) for n in needed):
        import make_test_videos
        make_test_videos.main()
