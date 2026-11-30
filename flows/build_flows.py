from pathlib import Path
import sys

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from flows.registry import BUILDERS

OUT = Path(__file__).resolve().parents[1] / "docs" / "flows"

DOC = Path(__file__).resolve().parents[1] / "docs" / "flows.md"
INTRO = Path(__file__).resolve().parent / "gioi_thieu.md"   # đoạn giới thiệu đề tài — sửa ở đây, không sửa docs/flows.md


def write_doc(flows):
    """Tài liệu flow sinh từ chính định nghĩa flow → luôn khớp với bản trình chiếu ở /flows/."""
    lines = ["# Tài liệu flow Thiên La", "",
             "Sinh tự động bởi `uv run python -X utf8 flows/build_flows.py` từ định nghĩa trong `flows/` — đừng sửa tay.",
             "Xem trình chiếu: mở `/flows/`, chọn nhóm **Thiên La**, bấm ▶ Trình chiếu.", "",
             INTRO.read_text(encoding="utf-8").strip(), "", "## Danh sách flow", "",
             "| # | Flow | Chủ đề | Thời lượng | Tóm tắt |", "|---|---|---|---|---|"]
    for i, f in enumerate(flows, 1):
        lines.append(f"| {i} | [{f.title}](#{f.id}) | {f.level} | {f.duration} | {f.subtitle} |")
    for f in flows:
        lines += ["", f'<a id="{f.id}"></a>', f"## {f.title}", "", f"`{f.id}` · {f.level} · {f.duration}", "", f.subtitle]
        if f.learn:
            lines += ["", "**Điểm chính:** " + " · ".join(f.learn)]
        lines += [""] + [f"{s.n}. **{s.title}** — {s.body}" for s in f.steps]
    DOC.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return DOC


if __name__ == "__main__":
    built = [build() for build in BUILDERS]
    for flow in built:
        print("saved:", flow.save(OUT))
    print("doc:", write_doc(built))
