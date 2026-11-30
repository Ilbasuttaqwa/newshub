from dataclasses import dataclass


@dataclass
class Sources:
    name: str
    description: str
    url: str
    identifier: str = ""


@dataclass
class Articles:
    source: Sources
    author: str
    title: str
    description: str
    url: str
    urlToImage: str
    publishedAt: str

    @classmethod
    def from_api(cls, data):
        source_data = data.get("source") or {}
        source = Sources(
            name=source_data.get("name") or "Sumber tidak diketahui",
            description="",
            url="",
            identifier=source_data.get("id") or "",
        )
        return cls(
            source=source,
            author=data.get("author") or "Redaksi",
            title=data.get("title") or "Tanpa judul",
            description=data.get("description") or "",
            url=data.get("url") or "",
            urlToImage=data.get("urlToImage") or "",
            publishedAt=data.get("publishedAt") or "",
        )
