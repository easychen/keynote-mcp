"""Serializable model of the parts of a Keynote deck we can inspect safely."""

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

RGB = Tuple[int, int, int]


@dataclass
class SlideObject:
    slide_number: int
    kind: str
    index: int
    x: float
    y: float
    width: float
    height: float
    text: str = ""
    font_name: Optional[str] = None
    font_size: Optional[float] = None
    text_color: Optional[RGB] = None
    rotation: Optional[float] = None
    opacity: Optional[float] = None
    file_name: Optional[str] = None
    locked: bool = False

    @property
    def object_id(self) -> str:
        return f"slide-{self.slide_number}:{self.kind}-{self.index}"

    def to_dict(self) -> Dict[str, Any]:
        result = asdict(self)
        result["object_id"] = self.object_id
        return result

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SlideObject":
        values = dict(data)
        values.pop("object_id", None)
        if values.get("text_color") is not None:
            values["text_color"] = tuple(values["text_color"])
        return cls(**values)


@dataclass
class SlideSnapshot:
    number: int
    objects: List[SlideObject] = field(default_factory=list)
    skipped: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "number": self.number,
            "skipped": self.skipped,
            "objects": [obj.to_dict() for obj in self.objects],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SlideSnapshot":
        return cls(
            number=data["number"],
            skipped=data.get("skipped", False),
            objects=[SlideObject.from_dict(item) for item in data.get("objects", [])],
        )


@dataclass
class DeckSnapshot:
    name: str
    width: float
    height: float
    slides: List[SlideSnapshot] = field(default_factory=list)
    file_path: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "width": self.width,
            "height": self.height,
            "file_path": self.file_path,
            "slides": [slide.to_dict() for slide in self.slides],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DeckSnapshot":
        return cls(
            name=data["name"],
            width=data["width"],
            height=data["height"],
            file_path=data.get("file_path"),
            slides=[SlideSnapshot.from_dict(item) for item in data.get("slides", [])],
        )
