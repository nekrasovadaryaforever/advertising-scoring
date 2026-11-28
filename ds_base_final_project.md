# Project: скоринг объявлений (is_high_demand)

---

## 0. Заметки со встреч и контекст задачи

Цель — построить модель скоринга объявлений: для каждого из них нужно рассчитывать оценку, отражающую ожидаемый уровень спроса в обозримом будущем относительно похожих объявлений в том же городе и того же типа жилья. Эта оценка будет складываться из нескольких компонентов: востребованности жилья на рынке, конкурентной цены и опыта проживания гостей — то есть рейтинга.

Бизнес-проблема: на платформе большое количество объявлений, значительная часть из них давно не активна, но продолжает попадаться в выдаче пользователям, что снижает конверсию и подрывает доверие пользователей. Вторая половина объявлений, являющихся активными, не отображается в топе выдачи, потому что не имеет рейтинга и истории.

Ожидаемый эффект от внедрения модели: 
1. понижение в выдаче неактивных объявлений;
2. продвижение активных объявлений; 
3. улучшение конверсии;
4. снижение нагрузки на ручную модерацию. 

Модель будет переобучаться раз в месяц. Каждое переобучение подразумевает пересчёт оценки для всех активных объявлений и загрузку результатов в поисковый индекс. 
Сама модель после обучения сериализуется и сохраняется в S3, оттуда её подхватывает сервис для батч-расчётов и применения в системе.

Рассчитанные оценки станут важным сигналом для системы:
* Объявления с высокой оценкой будут получать дополнительный приоритет в выдаче.
* Объявления с низкой оценкой будут показываться ниже.
* Объявления с экстремально низкой оценкой могут попадать в отдельный список для дополнительной проверки или применения бизнес-правил.

Рейтинг останется одним из сигналов, но перестанет быть главным фактором принятия решений.

#### Риски и открытые вопросы:

В текущем срезе у объявлений без оценок нет рейтинга, а значит, и компонента таргета, основанного на рейтинге. Для проекта это значит, что модель будет обучаться на объявлениях с историей, а её способность предсказывать спрос на новое жильё — это открытый вопрос.

Многоязычные данные. Для пилота не нужно решать эту проблему идеально: даже базовые текстовые признаки дадут полезный сигнал.

---

## 1. Наблюдения по данным

### listings — основная таблица

Признаки:
- **Объявление:** `id`, `name`, `description`, `neighborhood_overview`, `property_type`, `room_type`, `accommodates`, `bedrooms / beds`, `bathrooms / bathrooms_text`, `amenities`, `price`.
- **Условия аренды:** `minimum_nights / maximum_nights`, `minimum_minimum_nights / maximum_minimum_nights`, `minimum_maximum_nights / maximum_maximum_nights`, `minimum_nights_avg_ntm / maximum_nights_avg_ntm`.
- **Доступность:** `has_availability`, `availability_30 / 60 / 90 / 365`, `availability_eoy`.
- **Хозяин:** `host_id`, `host_since`, `host_response_time`, `host_response_rate`, `host_acceptance_rate`, `host_is_superhost`, `host_listings_count`, `host_total_listings_count`, `host_verifications`, `host_has_profile_pic`, `host_identity_verified`, `calculated_host_listings_count` (+ `_entire_homes / _private_rooms / _shared_rooms`).
- **Локация:** `neighbourhood_cleansed`, `neighbourhood_group_cleansed`, `latitude / longitude`.
- **Отзывы и рейтинги:** `number_of_reviews`, `number_of_reviews_ltm`, `number_of_reviews_l30d`, `number_of_reviews_ly`, `reviews_per_month`, `first_review / last_review`, `review_scores_rating`, `review_scores_accuracy / cleanliness / checkin / communication / location / value`.
- **Прочее:** `instant_bookable`, `source`, `estimated_occupancy_l365d`, `estimated_revenue_l365d`.

#### Вопросы

- **Размер и структура.** Сколько в данных объявлений? Сколько признаков? Есть ли дубликаты по `id`?
- Почему это важно: дубликаты означают, что модель увидит одно объявление несколько раз.
- Ответ:
amsterdam_listings содержит 20 648 объявлений, 64 признака, 9 557 дубликатов;
chicago_listings содержит 17 264 объявления, 64 признака, 7 764 дубликата;
la_listings содержит 91 427 объявлений, 64 признака, 40 683 дубликата;
london_listings содержит 193 341 объявление, 64 признака, 84 897 дубликатов;
lyon_listings содержит 19 312 объявления, 64 признака, 8 950 дубликатов;
munich_listings содержит 15 409 объявлений, 64 признака, 6 502 дубликата; 
nyc_listings содержит 72 597 объявлений, 64 признака, 35 420 дубликатов;
paris_listings содержит 165 785 объявлений, 64 признака, 77 071 дубликат;
toronto_listings содержит 37 244 объявления, 64 признака, 13 919 дубликатов;
vienna_listings содержит 28 398 объявлений, 64 признака, 12 578 дубликатов.
Итого: 661425 объявлений с 297341 дубликатом

- **Типы данных.** Какие типы данных в каждой колонке? Проверьте признак `price`: убедитесь, что он не записан строкой со знаком `$` (`$150.00`).
- Почему это важно: числа в строковом формате не считаются, их нужно преобразовать.
- Ответ:
Типы данных: 
id	numeric
source	text
name	text
description	text
neighborhood_overview	text
host_id	numeric
host_since	date
host_response_time	text
host_response_rate	text
host_acceptance_rate	text
host_is_superhost	boolean
host_listings_count	numeric
host_total_listings_count	numeric
host_verifications	text
host_has_profile_pic	boolean
host_identity_verified	boolean
neighbourhood_cleansed	text
neighbourhood_group_cleansed	text
latitude	double precision
longitude	double precision
property_type	text
room_type	text
accommodates	numeric
bathrooms	numeric
bathrooms_text	text
bedrooms	numeric
beds	numeric
amenities	text
price	text
minimum_nights	numeric
maximum_nights	numeric
minimum_minimum_nights	numeric
maximum_minimum_nights	numeric
minimum_maximum_nights	numeric
maximum_maximum_nights	numeric
minimum_nights_avg_ntm	numeric
maximum_nights_avg_ntm	numeric
has_availability	boolean
availability_30	numeric
availability_60	numeric
availability_90	numeric
availability_365	numeric
numeric_of_reviews	numeric
numeric_of_reviews_ltm	numeric
numeric_of_reviews_l30d	numeric
availability_eoy	numeric
numeric_of_reviews_ly	numeric
estimated_occupancy_l365d	numeric
estimated_revenue_l365d	text
first_review	date
last_review	date
review_scores_rating	numeric
review_scores_accuracy	numeric
review_scores_cleanliness	numeric
review_scores_checkin	numeric
review_scores_communication	numeric
review_scores_location	numeric
review_scores_value	numeric
instant_bookable	boolean
calculated_host_listings_count	numeric
calculated_host_listings_count_entire_homes	numeric
calculated_host_listings_count_private_rooms	numeric
calculated_host_listings_count_shared_rooms	numeric
reviews_per_month	numeric

Признак `price` записан со знаком доллара и имеет текстовый тип данных.

- **Пропуски.** Какова доля пропусков в каждой колонке? Перечислите колонки с долей > n%.
- Почему это важно: колонки с большим числом пропусков могут навредить. При этом сам факт пропуска бывает сигналом: к примеру, много пустых полей в `review_scores_rating` покажет, что отзывов нет.
- Ответ: 
Выберем долю пропусков равную 40% Такой порог - хороший компромисс между полезными признаками с пропусками и теми признаками, в которых пропусков слишком много и их надо обрабатывать отдельно или удалить. Также такой порог учитывает, что объем обрабатываемых данных довольно большой. Ниже укажем признаки, в которых есть пропуски больше выбранного порога.

В таблице amsterdam_listings пропуски имеют признаки: neighbourhood_group_cleansed (100%), neighborhood_overview (49%), estimated_revenue_l365d (41%), price (41%), beds (41%), bathrooms (40%);
В таблице chicago_listings пропуски имеют признаки: neighbourhood_group_cleansed (100%), neighborhood_overview (45%);
В таблице la_listings пропуски имеют признаки: price (60%), estimated_revenue_l365d (60%), neighborhood_overview (57%);
В таблице london_listings пропуски имеют признаки: neighbourhood_group_cleansed (100%), neighborhood_overview (57%);
В таблице lyon_listings пропуски имеют признаки: neighbourhood_group_cleansed (100%), neighborhood_overview (49%), host_response_rate (47%), host_response_time (47%), price (44%), beds (44%), estimated_revenue_l365d (44%), bathrooms (44%), host_acceptance_rate (41%);
В таблице munich_listings пропуски имеют признаки: neighbourhood_group_cleansed (100%), neighborhood_overview (69%);
В таблице nyc_listings пропуски имеют признаки: estimated_revenue_l365d (100%), instant_bookable (100%), neighborhood_overview (100%), host_since (100%), host_response_time (100%), host_response_rate (100%), host_acceptance_rate (100%), host_total_listings_count (100%), host_verifications (100%), price (46%);
В таблице paris_listings пропуски имеют признаки: neighbourhood_group_cleansed (100%), price (67%), beds (67%), estimated_revenue_l365d (67%), bathrooms (67%), neighborhood_overview (51%);
В таблице toronto_listings пропуски имеют признаки: neighbourhood_group_cleansed (100%), neighborhood_overview (75%), host_response_rate (61%), host_response_time (61%), price (58%), host_acceptance_rate (58%), estimated_revenue_l365d (58%), host_since (42%), host_total_listings_count (42%), host_verifications (42%), instant_bookable (42%);
В таблице vienna_listings пропуски имеют признаки: neighbourhood_group_cleansed (100%), neighborhood_overview (54%).

- **Города.** Сколько объявлений по каждому городу?
- Почему это важно: рынки разных городов отличаются друг от друга, количество объявлений — это маркер, который влияет на таргет и признаки.
- Ответ: см. выше. Топ 3 самых больших городов по количеству объявлений: Лондон, Париж, Лос-Анджелес.

### calendar — таблица доступности

Признаки: `listing_id`, `date`, `available` (где `t` — свободно, `f` — занято или заблокировано), `price`, `adjusted_price`, `minimum_nights`, `maximum_nights`.

#### Вопросы

- **Размер.** Сколько строк в таблице? Сколько уникальных `listing_id`? Какой диапазон дат?
- Почему это важно: если таблица `calendar` покрывает только три месяца — `occupancy_rate` считается по неполным данным.
- Ответ:
amsterdam_calendars содержит 3 825 200 строк в таблице, 10 480 уникальных `listing_id`, диапазон дат с 2025-09-11 по 2026-09-10;
chicago_calendars содержит 3 161 995 строк в таблице, 8 663 уникальных `listing_id`, диапазон дат с 2025-09-22 по 2026-09-23;
la_calendars содержит 16 638 552 строк в таблице, 45 585 уникальных `listing_id`, диапазон дат с 2025-12-04 по 2026-12-10;
london_calendars содержит 35 357 974 строк в таблице, 96 871 уникальных `listing_id`, диапазон дат с 2025-09-14 по 2026-09-17;
lyon_calendars содержит 3 521 155 строк в таблице, 9 647 уникальных `listing_id`, диапазон дат с 2025-09-18 по 2026-09-17;
munich_calendars содержит 3 020 010 строк в таблице, 8 274 уникальных `listing_id`, диапазон дат с 2025-09-27 по 2026-09-26;
nyc_calendars содержит 13 302 439 строк в таблице, 36 445 уникальных `listing_id`, диапазон дат с 2026-02-13 по 2027-02-13;
paris_calendars содержит 29 876 359 строк в таблице, 81 853 уникальных `listing_id`, диапазон дат с 2025-09-12 по 2026-09-14;
toronto_calendars содержит 5 758 259 строк в таблице, 15 776 уникальных `listing_id`, диапазон дат с 2026-01-16 по 2027-01-16;
vienna_calendars содержит 5 154 902 строк в таблице, 14 123 уникальных `listing_id`, диапазон дат с 2025-09-14 по 2026-09-14.

- **Колонка `available`.** Какие уникальные значения она содержит? Какое соотношение значений `t` и `f`? Есть ли пропуски?
- Ответ: колонка содержит логический тип данных во всех таблицах с двумя значениями True и False. 
amsterdam_calendars: соотношение 985 668 `t` (26%) против 2 839 532 `f` (74%). Пропусков нет;
chicago_calendars: соотношение 1 992 087 `t` (63%) против 1 169 908 `f` (37%). Пропусков нет; 
la_calendars: соотношение 9 765 136 `t` (59%) против 6 873 416 `f` (41%). Пропусков нет; 
london_calendars: соотношение 14 044 108 `t` (40%) против 21 313 866 `f` (60%). Пропусков нет; 
lyon_calendars: соотношение 1 101 158 `t` (31%) против 2 419 997 `f` (69%). Пропусков нет; 
munich_calendars: соотношение 1 083 487 `t` (36%) против 1 936 523 `f` (64%). Пропусков нет; 
nyc_calendars: соотношение 6 022 311 `t` (45%) против 7 280 128 `f` (55%). Пропусков нет;
paris_calendars: соотношение 10 419 754 `t` (35%) против 19 456 605 `f` (65%). Пропусков нет; 
toronto_calendars: соотношение 3 573 714 `t` (62%) против 2 184 545 `f` (38%). Пропусков нет; 
vienna_calendars: соотношение 2 270 404 `t` (44%) против 2 884 498 `f` (56%). Пропусков нет; 

- **Колонка `price`.** Совпадает ли формат колонки с полем `price` в таблице `listings`? Есть ли нулевые или отрицательные цены?
- Ответ: колонки `price` во всех таблицах `calendars` пустые.


- **Покрытие объявлений.** Все ли `listing_id` из `listings` есть в `calendar`? Если нет — что делать с объявлениями без календаря? 
- Ответ:
Из таблицы amsterdam_listings нет 611 `listing_id` в `calendars`;
Из таблицы chicago_listings нет 838 `listing_id` в `calendars`;
Из таблицы la_listings нет 5 159 `listing_id` в `calendars`;
Из таблицы london_listings нет 11 573 `listing_id` в `calendars`;
Из таблицы lyon_listings нет 715 `listing_id` в `calendars`;
Из таблицы munich_listings нет 633 `listing_id` в `calendars`;
Из таблицы nyc_listings нет 732 `listing_id` в `calendars`;
Из таблицы paris_listings нет 6 861 `listing_id` в `calendars`;
Из таблицы toronto_listings нет 7 549 `listing_id` в `calendars`;
Из таблицы vienna_listings нет 1 697 `listing_id` в `calendars`.
Объявления без календаря можно удалить. Раз их там нет, то объявление, скорее всего, спящее

### reviews — таблица отзывов

Признаки: `listing_id`, `date`, `reviewer_id`, `comments`.

#### Вопросы

- **Размер.** Сколько в таблице отзывов? Сколько уникальных `listing_id`? Сколько объявлений из `listings` без отзывов?
- Почему это важно: объявления без отзывов — признак особых случаев: жильё либо новое, либо неактивное.
- Ответ:
В amsterdam_reviews 515 387 отзывов, уникальных `listing_id` 9 903, без отзывов 1 892 объявлений;
В chicago_reviews 519 761 отзывов, уникальных `listing_id` 7 613, без отзывов 3 185 объявлений;
В la_reviews 1 891 200 отзывов, уникальных `listing_id` 36 726, без отзывов 23 629 объявлений;
В london_reviews 2 270 643 отзывов, уникальных `listing_id` 81 113, без отзывов 45 894 объявлений;
В lyon_reviews 450 807 отзывов, уникальных `listing_id` 8 415, без отзывов 3 478 объявлений;
В munich_reviews 234 949 отзывов, уникальных `listing_id` 6 806, без отзывов 3 042 объявлений;
В nyc_reviews 1 019 386 отзывов, уникальных `listing_id` 25 365, без отзывов 22 604 объявлений;
В paris_reviews 2 360 017 отзывов, уникальных `listing_id` 69 211, без отзывов 35 847 объявлений;
В toronto_reviews 685 095 отзывов, уникальных `listing_id` 17 855, без отзывов 7 750 объявлений;
В vienna_reviews 658 531 отзывов, уникальных `listing_id` 13 120, без отзывов 4 437 объявлений.

- **Даты отзывов.** Какой диапазон дат? Есть ли очень старые отзывы, от 5 лет и старше? Включать ли их в данные для моделирования?
- Ответ:
В amsterdam_reviews отзывы c 2010-08-22 по 2025-09-11;
В chicago_reviews отзывы с 2009-07-03 по 2025-09-23;
В la_reviews отзывы с 2009-05-26 по 2025-12-09;
В london_reviews отзывы с 2009-12-21 по 2025-09-17;
В lyon_reviews отзывы с 2010-11-15 по 2025-09-18;
В munich_reviews отзывы с 2011-06-04 по 2025-09-27;
В nyc_reviews отзывы с 2009-05-25 по 2026-02-13;
В paris_reviews отзывы с 2009-06-30 по 2025-09-15;
В toronto_reviews отзывы с 2009-08-20 по 2026-01-16;
В vienna_reviews отзывы с 2010-08-04 по 2025-09-14.

Очень старые отзывы (от 5 лет и старше) в таблицах есть, их включать в данные для моделирования не стоит, т. к. эти отзывы могут относиться к уже неактивным объявлениям и не отражают актуальную картину сдачи жилья. 

- **Колонка `comments`.** На каких языках написаны отзывы? Чтобы узнать, можете проверить случайные. Есть ли среди отзывов очень короткие (одно-два слова)? Есть ли пустые?
- Ответ: 
Отзывы написаны на языках: английский, немецкий, французский, китайский, украинский, греческий, русский. Пустых отзывов нет. Короткие отзывы (в два слова) есть.

---

## 2. План проекта

**2.1. Формулировка задачи своими словами.** Нужно предсказать спрос жилья в ближайшем будущем в его городе относительно объявлений такого же типа. Предсказание должно строиться на признаках из трех типов таблиц: listings, calendar, reviews. С помощью этого прогноза будут продвигаться активные объявления и игнорироваться спящие.

**2.2. Объект моделирования и таргет**
- Определите, что описывает одна строка в обучающей выборке.
- Пропишите, как рассчитывается показатель `is_high_demand`. Укажите формулу и то, из каких таблиц нужно взять данные.
- Укажите, какие параметры нельзя использовать в качестве признаков и почему. Это может быть связано с утечкой данных.

Одна строка обучающей выборки описывает одно объявление. Ключевой объект - id (уникальный идентификатор объявления)

`is_high_demand` бинарная переменная. 1 - спрос на объявление выше, чем у похожих объявлений в этом городе этого типа, 0 - в остальных случаях. Расчет осуществляется следующим образом: 
median_reviews_ltm = медиана numeric_of_reviews_ltm
median_price       = медиана price
median_rating      = медиана review_scores_rating
price_ratio  = price / median_price
rating_ratio = review_scores_rating / median_rating
is_high_demand = 1, если:
    numeric_of_reviews_ltm > median_reviews_ltm   ← момент времени: выше рынка
    И price_ratio >= 1                           ← способность: цена не ниже рынка
    И rating_ratio >= 1                          ← готовность: рейтинг не ниже рынка
0 иначе
Все вычисления осуществляются в срезе город+тип жилья. Основные данные берутся из таблицы listings

Параметры, которые нельзя использовать: numeric_of_reviews_ltm, review_scores_rating, медианы этих признаков, price_ratio, rating_ratio, признаки таблиц calendar И reviews, т. к. они могут содержать информацию о моментах после прогноза, estimated_occupancy_l365d, estimated_revenue_l365d.

**2.3. Признаки.** 

Числовые признаки: price, accommodates, bedrooms, beds, bathrooms, review_scores_rating, host_listings_count. Числовые признаки помогут оценить конкурентноспособность объявления.

Категориальные признаки: property_type, room_type, neighbourhood_cleansed. Категориальные признаки определяют сегмент жилья.

Текстовые признаки: description, neighborhood_overview, amenities, comments. Из текстовых признаков можно выделить информацию, которая не отражена в числовых признаках.

**2.4. Новые признаки.** 
а) Доля активных объявлений показывает вовлеченность хозяина в работу
Описание: процент активных объявлений от общего количества
Расчет: host_listings_count / host_total_listings_count
б) Динамика отзывов
Описание: темп роста отзывов
Расчет: (numeric_of_reviews_ltm - numeric_of_reviews_ly) / numeric_of_reviews_ly
Растущий темп отзывов указывает на увеличивающийся спрос
в) Доступность бронирования
Описание: доля свободных дней
Расчет: availability_365 / 365
Высокая доступность может указывать на низкий спрос
г) Соотношение цены и рейтинга показывает соотношение цена-качество
Описание: оценка ценности предложения
Расчет: price / review_scores_rating
д) Стабильность рейтинга указывает на качество сервиса
Описание: стандартное отклонение оценок
Расчет: stddev(review_scores_rating) 

**2.5. Модели для обучения.** 
В качестве baseline-модели используем логистическую регрессию с гиперпараметрами по умолчанию. Она подойдет в качестве baseline из-за своей простоты реализации и интерпретации результатов. К тому же зависимость между таргетом и признаками в некоторых случаях кажется линейной: цена напрямую влияет на спрос, качество жилья, его тип, расположение и т. п.
Далее рассмотрим еще две модели: 
1. RandomForest с подбором гиперпараметров n_estimators (количество деревьев), max_depth (максимальная глубина), max_features (количество признаков). Рассмотрим эту модель, чтобы уловить нелинейные зависимости между целевой переменной и признаками;
2. CatBoost с подбором гиперпараметров depth (глубина деревьев), learning_rate (шаг обучения), l2_leaf_reg (регуляризация), iterations (количество итераций). Данная модель имеет встроенную обработку категориальных признаков, хорошо справляется с разреженными данными (данными, в которых много пропусков).


**2.6. Оценка модели.** 
1. ROC-AUC покажет способность модели различать востребованные и невостребованные объявления при разных порогах. Это поможет оценить общую качество модели без привязки к конкретному порогу;
2. Precision минимизирует количество "мёртвых" объявлений в верхней части поиска;
3. F1-score поможет найти компромисс между пропуском хороших объявлений и показом плохих;


**2.7. Риски и открытые вопросы**
1. Возможный дрейф данных;
2. Как распределены количество объявлений у хозяев, цены на рынке;
3. Наиболее востребованные типы жилья;
4. Ключевые слова в наиболее успешных объявлениях;
5. Распределение объявлений по районам. 

---

## 3. Сборка обучающей таблицы и целевой переменной

Сбор таблицы: 
1. В каждую таблицу был добавлен признак города;
2. Удалены столбцы со 100% пропусками;
3. Все таблицы типа listings были объединены в одну с помощью метода pd.concat();
4. Устолбец price был очищен от пропусков и знака $;
5. Была создана целевая переменная `is_high_demand`.

Медианы по сегментам были рассчитаны с помощью группировки по городам и типу жилья с помощью функции transform('median'), примененной к столбцам 'numeric_of_reviews_ltm', 'price', 'review_scores_rating' в сгруппированном датасете. 

Признак `is_high_demand` был рассчитан по правилу из задания (см. выше). Удалены во избежание утечки данных признаки: 'numeric_of_reviews_ltm', 'review_scores_rating' и промежуточные признаки, созданные во время вычисления целевой переменной.

---

## 4. EDA

1. для получения единого датасета были выгружены и объеденны в одну таблицы listings всех 10 городов;
2. создана целевая переменная is_high_demand согласно требованию задания;
3. в целевой переменной был обнаружен дисбаланс классов 13% класса 1 против 87% класса 0;
4. были обнаружены столбцы со 100% пропусками, выбросы в столбцах с хараектристиками жилья. Все они были обработаны с помощью фильтрации и удаления. Также были удалены признаки, дублирующие друг друга. После удаления остались признаки: 'host_is_superhost', 'host_listings_count', 'host_has_profile_pic', 'host_identity_verified', 'latitude', 'longitude', 'room_type', 'accommodates', 'bathrooms', 'bedrooms', 'beds', 'amenities', 'price', 'minimum_nights', 'maximum_nights', 'maximum_nights_avg_ntm', 'has_availability', 'availability_30', availability_365', 'numeric_of_reviews', 'numeric_of_reviews_l30d', 'availability_eoy', 'numeric_of_reviews_ly', 'review_scores_accuracy', 'review_scores_cleanliness', 'review_scores_checkin', 'review_scores_communication', 'review_scores_location', 'review_scores_value', 'calculated_host_listings_count', 'calculated_host_listings_count_entire_homes', 'calculated_host_listings_count_private_rooms', 'calculated_host_listings_count_shared_rooms' и целевая переменная 'is_high_demand';
5. с целевой переменной сильнее всего коррелируют признаки: host_is_superhost, estimated_occupancy_l365d, review_scores_value, price, review_scores_cleanliness, но признак estimated_occupancy_l365d удален в связи с его отсутствием в данных для batch-инференса;
6. основная часть объявлений находится в диапазоне 0-100 долларов;
7. в объявлениях с высоким спросом средние оценки чуть выше, чем в обычных объявлениях;
8. на основе признака amenities был создан признак number_amenities с количеством перечисленных удобств. Сам признак amenities был удален;
9. числовые признаки были отмасштабированы с помощью StandarScaler, категориальные были закодированы с помощью OneHotEncoder, бинарные признаки были оставлены без изменений;
10. сформулирована стратегия разделения на обучающую и тестовую выборки: 60% на обучение, 20% на тест и 20% на валидацию с обязательной стратификаицей целевой переменной из-за дисбаланса классов. 
11. полученный датасет сохранен.

---

## 5. Признаки и обработка текста

Текстовые признаки: name, description, bathrooms_text, amenities
Признак description был удален, т. к. он избыточно дублировал всю имеющуюся в других признаках информацию о жилье: name, bedrooms, bathrooms и т. п.
Признак bathrooms_text был удален, т. к. он отражал ту же самую информацию, что числовой признак bathrooms только с текстовой припиской shared baths или private bath. 
Признак amenities был использован для создания признака number_amenities и удален.
Признак name удален по тем же соображениям, что и признак description.

---

## 6. Моделирование и эксперименты

Для проведения экспериментов выборка была разделена на три составляющие: обучающую, валидационную и тестовую в пропорциях 60%, 20%, 20%. 

В качестве baseline-модели была выбрана логистическая регрессия с гипараметрами по умолчанию. Далее в экспериментах были рассмотрены модели случайного леса и CatBoost с гиперпараметрами по умолчанию. Использовались для обучения эих моделей все признаки собранного датасета. Лучше всего показала себя модель CatBoost.
| № | Алгоритм | Признаки | Дисбаланс | ROC-AUC | F1 | Precision | Recall | Примечание |
|---|----------|----------|-----------|---------|----|-----------|---------|-----------|
| 1 | Baseline | все | 88% класса 0, 12% класса 1 | 0.88 | 0.36 | 0.64 | 0.25 | |
| 2 | RandomForest| все | 88% класса 0, 12% класса 1 | 0.97 | 0.72 | 0.84 | 0.62 | улучшение метрик относительно baseline |
| 3 | CatBoost | все | 88% класса 0, 12% класса 1 | 0.98 | 0.76 | 0.8 | 0.72 | улучшение метрик относительно RandomForest |

После выбора CatBoost в качестве основной модели для нее были подобраны лучшие гиперпараметры с помощью Optuna. 'iterations': 796, 'depth': 8, 'learning_rate': 0.16434592105481083, 'l2_leaf_reg': 5.484413411035302. При данных значениях получены метрики: ROC-AUC: 0.98, f1: 0.78, precision: 0.81, recall: 0.74

При тестировании модели получены метрики ROC-AUC: 0.98, f1: 0.79, precision: 0.82, recall: 0.75, что говорит о стабильности модели и отсутствии переобучения.

---

## 7. Оценка и бизнес-интерпретация

Модель отлично ранжирует объекты: вероятность положительного класса у реальных объявлений с высоким спросом в среднем сильно выше, чем у обычных. Из всех объектов, которые модель назвала «целевыми», примерно 82% действительно таковы. Модель находит 75% всех реально положительных случаев, но четверть из них упускает. 

Модель рекомендуется к внедрению. Можно подобрать порог классификации для нее, чтобы повысить значение recall для более лучшего распознавания объявлений с высоким спросом.

Карточка модели:

**Задача:** бинарная классификация — предсказание высокого спроса на объявление.

**Целевая переменная:** `is_high_demand`.

**Алгоритм:** *CatBoost*.

**Гиперпараметры:** 'iterations': 796, 'depth': 8, 'learning_rate': 0.16434592105481083, 'l2_leaf_reg': 5.484413411035302..

**Признаки:** *'host_is_superhost', 'host_listings_count', 'host_has_profile_pic', 'host_identity_verified', 'latitude', 'longitude', 'room_type', 'accommodates', 'bathrooms', 'bedrooms', 'beds', 'amenities', 'price', 'minimum_nights', 'maximum_nights', 'maximum_nights_avg_ntm', 'has_availability', 'availability_30', availability_365', 'numeric_of_reviews', 'numeric_of_reviews_l30d', 'availability_eoy', 'numeric_of_reviews_ly', 'review_scores_accuracy', 'review_scores_cleanliness', 'review_scores_checkin', 'review_scores_communication', 'review_scores_location', 'review_scores_value', 'calculated_host_listings_count', 'calculated_host_listings_count_entire_homes', 'calculated_host_listings_count_private_rooms', 'calculated_host_listings_count_shared_rooms';*.

**Метрики на тестовой выборке:**

| Метрика | Значение |
|---------|----------|
| ROC-AUC | 0.98 |
| F1 | 0.79 |
| Precision | 0.82 |
| Recall | 0.75 |

**Топ-5 важных признаков по SHAP:** *1. price, numeric_of_reviews_ly, numeric_of_reviews, review_scores_accuracy, review_scores_value*.

**Ограничения модели:** *модель верно определяет 75% реальных объявлений с высоким спросом. Получается, четвертая часть таких объявлений упускается*.

**Рекомендация к внедрению:** *модель готова к внедрению, т. к. она показала свою стабильность в сравнении результатов валидации и тестирования*.