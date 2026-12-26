from skydive_agent.desktop_skills import serve
from skydive_agent.desktop_skills.vision import annotate as annotate_image
from skydive_agent.desktop_skills.uia_region import annotate_control


def annotate(query, jpeg):
    if query.startswith("控件 "):
        return annotate_control(query[3:])
    return annotate_image(query, jpeg)


if __name__ == "__main__":
    serve("annotate", annotate, screen=True)
