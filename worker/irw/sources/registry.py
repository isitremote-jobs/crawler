from __future__ import annotations

from irw.sources.amazon import AmazonAdapter
from irw.sources.ashby import AshbyAdapter
from irw.sources.base import BaseAdapter
from irw.sources.greenhouse import GreenhouseAdapter
from irw.sources.http import HttpClient
from irw.sources.lever import LeverAdapter
from irw.sources.oracle import OracleAdapter
from irw.sources.personio import PersonioAdapter
from irw.sources.recruitee import RecruiteeAdapter
from irw.sources.remotive import RemotiveAdapter
from irw.sources.smartrecruiters import SmartRecruitersAdapter
from irw.sources.teamtailor import TeamtailorAdapter
from irw.sources.workable import WorkableAdapter
from irw.sources.workday import WorkdayAdapter


def build_adapters(http: HttpClient) -> dict[str, BaseAdapter]:
    adapters: list[BaseAdapter] = [
        GreenhouseAdapter(http),
        LeverAdapter(http),
        AshbyAdapter(http),
        SmartRecruitersAdapter(http),
        RecruiteeAdapter(http),
        WorkdayAdapter(http),
        AmazonAdapter(http),
        RemotiveAdapter(http),
        TeamtailorAdapter(http),
        PersonioAdapter(http),
        WorkableAdapter(http),
        OracleAdapter(http),
    ]
    return {adapter.name: adapter for adapter in adapters}
