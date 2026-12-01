from scroller.domain.models import Exclusions, Product, filter_product, parse_ozon_code


def test_parse_numeric_code() -> None:
    assert parse_ozon_code("123456789") == "123456789"


def test_parse_ozon_product_url() -> None:
    assert parse_ozon_code("https://www.ozon.ru/product/tovar-123456789") == "123456789"


def test_title_exclusion_is_case_insensitive() -> None:
    exclusions = Exclusions(titles=("черный телефон",))
    allowed, reason = filter_product(
        Product(code="123", title="Смартфон Чёрный Телефон"),
        exclusions,
    )
    assert not allowed
    assert reason == "название исключено"


def test_unknown_code_is_skipped_when_codes_active() -> None:
    allowed, reason = filter_product(Product(code=None), Exclusions(codes=("123",)))
    assert not allowed
    assert reason == "неизвестный код"


def test_brand_requires_exact_normalized_match() -> None:
    exclusions = Exclusions(brands=("samsung",))
    allowed, reason = filter_product(
        Product(code="123", title="Samsung Galaxy", brand="Samsung"),
        exclusions,
    )
    assert not allowed
    assert reason == "бренд исключён"


def test_title_normalizes_spaces_and_yo() -> None:
    exclusions = Exclusions(titles=("черный  телефон",))
    allowed, reason = filter_product(
        Product(code="123", title="смартфон  Чёрный   телефон"),
        exclusions,
    )
    assert not allowed
    assert reason == "название исключено"


def test_brand_requires_data_when_brand_exclusion_active() -> None:
    allowed, reason = filter_product(
        Product(code="123", title="Телефон"),
        Exclusions(brands=("samsung",)),
    )
    assert not allowed
    assert reason == "недостаточно данных для проверки исключений"
