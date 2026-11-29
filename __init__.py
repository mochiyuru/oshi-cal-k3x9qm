from .demo import DemoFetcher
from .helloproject import HelloProjectJsonFetcher, HelloProjectNewsFetcher
from .ics import IcsFetcher
from .rss import RssFetcher

# type名 -> Fetcherクラス。サイト別のHTML Fetcherはここに追加していく。
#   例: "hello_project_schedule": HelloProjectScheduleFetcher
FETCHERS = {
    "rss": RssFetcher,
    "ics": IcsFetcher,
    "helloproject_json": HelloProjectJsonFetcher,
    "helloproject_news": HelloProjectNewsFetcher,
    "demo": DemoFetcher,
}
