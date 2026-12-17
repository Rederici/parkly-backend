"""Профили передвижения и расчёт времени прохождения рёбер.

Профиль определяет скорость для класса дороги и учитывает ограничение скорости.
Набор профилей задаёт поддерживаемые режимы передвижения.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from parkly.routing.exceptions import UnsupportedTravelMode
from parkly.routing.types import TravelMode

from .source import RoadClass

DEFAULT_SPEEDS_KPH: dict[RoadClass, float] = {
    RoadClass.MOTORWAY: 110.0,
    RoadClass.TRUNK: 90.0,
    RoadClass.PRIMARY: 70.0,
    RoadClass.SECONDARY: 60.0,
    RoadClass.TERTIARY: 50.0,
    RoadClass.RESIDENTIAL: 30.0,
    RoadClass.LIVING_STREET: 20.0,
    RoadClass.SERVICE: 20.0,
    RoadClass.ROAD: 40.0,
    RoadClass.TRACK: 15.0,
    RoadClass.PATH: 5.0,
    RoadClass.FOOTWAY: 5.0,
    RoadClass.PEDESTRIAN: 5.0,
    RoadClass.CYCLEWAY: 10.0,
    RoadClass.STEPS: 3.0,
}


@dataclass(frozen=True, slots=True)
class TravelProfile:
    """Правила скорости для одного режима передвижения.

    Attributes:
        mode: Режим, к которому относится профиль.
        speeds_kph: Скорости по классам дорог.
        fallback_speed_kph: Скорость для классов без явного значения.
        respect_speed_limit: Учитывать ли тег `maxspeed`.
        minimum_speed_kph: Минимальная скорость, чтобы избежать деления на ноль.

    Examples:
        >>> profile = TravelProfile(mode=TravelMode.DRIVING)
        >>> profile.speed_kph(RoadClass.RESIDENTIAL, 30.0)
        30.0
    """

    mode: TravelMode
    speeds_kph: Mapping[RoadClass, float] = field(default_factory=lambda: MappingProxyType(DEFAULT_SPEEDS_KPH))
    fallback_speed_kph: float = 20.0
    respect_speed_limit: bool = True
    minimum_speed_kph: float = 1.0

    def speed_kph(self, road_class: RoadClass, speed_limit_kph: float | None) -> float:
        """Возвращает скорость для класса дороги.

        Args:
            road_class: Класс дороги.
            speed_limit_kph: Ограничение скорости или `None`.

        Returns:
            Скорость в км/ч с учётом ограничения.
        """
        speed = self.speeds_kph.get(road_class, self.fallback_speed_kph)
        if self.respect_speed_limit and speed_limit_kph is not None and speed_limit_kph > 0.0:
            speed = min(speed, speed_limit_kph)
        return max(speed, self.minimum_speed_kph)

    @property
    def max_speed_kph(self) -> float:
        """Возвращает максимальную скорость профиля.

        Returns:
            Максимальная скорость в км/ч.
        """
        candidates = [*self.speeds_kph.values(), self.fallback_speed_kph]
        return max(candidates)

    @property
    def max_speed_mps(self) -> float:
        """Возвращает максимальную скорость профиля в м/с.

        Returns:
            Максимальная скорость в м/с.
        """
        return self.max_speed_kph / 3.6


@dataclass(frozen=True, slots=True)
class TravelProfiles:
    """Набор профилей поддерживаемых режимов.

    Attributes:
        profiles: Соответствие режима и профиля.

    Raises:
        ValueError: Если набор пуст.
    """

    profiles: Mapping[TravelMode, TravelProfile]

    def __post_init__(self) -> None:
        """Проверяет, что набор профилей не пуст.

        Raises:
            ValueError: Если профили отсутствуют.
        """
        if not self.profiles:
            raise ValueError("TravelProfiles требует хотя бы один режим")

    @classmethod
    def default(cls) -> TravelProfiles:
        """Создаёт профили `DRIVING` и `WALKING` по умолчанию.

        Returns:
            Готовый набор профилей.
        """
        return cls(
            MappingProxyType(
                {
                    TravelMode.DRIVING: TravelProfile(
                        mode=TravelMode.DRIVING,
                        speeds_kph=MappingProxyType(DEFAULT_SPEEDS_KPH),
                        fallback_speed_kph=20.0,
                    ),
                    TravelMode.WALKING: TravelProfile(
                        mode=TravelMode.WALKING,
                        speeds_kph=MappingProxyType(dict.fromkeys(RoadClass, 5.0)),
                        fallback_speed_kph=5.0,
                        respect_speed_limit=False,
                    ),
                }
            )
        )

    @property
    def modes(self) -> tuple[TravelMode, ...]:
        """Возвращает поддерживаемые режимы.

        Returns:
            Кортеж режимов в порядке регистрации.
        """
        return tuple(self.profiles)

    def get(self, mode: TravelMode) -> TravelProfile:
        """Возвращает профиль режима.

        Args:
            mode: Режим передвижения.

        Returns:
            Профиль режима.

        Raises:
            UnsupportedTravelMode: Если режим не зарегистрирован.
        """
        try:
            return self.profiles[mode]
        except KeyError:
            raise UnsupportedTravelMode(f"Режим {mode!r} не поддерживается") from None


DEFAULT_PROFILES = TravelProfiles.default()
