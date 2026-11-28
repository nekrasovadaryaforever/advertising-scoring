# Структура репозитория

FinalShortTemplate
├── dags/
│   ├── dag.py      	     # DAG Airflow
│   └── preprocessing.py     # логика предобработки и построения признаков                          
├── jupyter/
│   ├── EDA.ipynb            # EDA: пропуски, дубликаты, выбросы, доли, распределение
│   ├── Моделирование.ipynb  # обучение моделей, подбор гиперпараметров, рассчет метрик
├── READ.md                  # инструкция к репозиторию
├── dag.md                   # описание DAG
├── ds_base_final_project.md # основные заметки и наблюдения по проекту
└── requirements.txt         # версии библиотек

## Логика обучения:

1. логистическая регрессия была выбрана в качестве baseline-модели;
2. были обучены случайный лес и CatBoost с гиперпараметрами по умолчанию;
3. CatBoost показала лучшие результаты на валидации, поэтому для этой модели были подобраны лучшие гиперпараметры через Optuna;
4. Лучшая модель сохранена в S3.

## Хранение артефактов: 

1. получаемая дата инференса сохраняется в XCom;
2. модель и предобработанные данные сохраняются в S3 по указанному S3_BUCKET и названию файла;
3. Variables Airflow хранят S3_BUCKET, MODEL_KEY, S3_ACCESS_KEY_ID и S3_SECRET_KEY;
4. Созданные Connections: aws_default для подключения к S3, postgres_default для подключения к базе данных PostgreSQL.

## Соединения (Connections):

* PostgreSQL: 
	* Connection Id: postgres_default
	* Conn Type: Postgres
	* Host, Port, Login, Password, Schema: данные для подключения к БД с таблицами.

* S3: 
	* Connection Id: aws_default
	* Conn Type: Amazon Web Services
	* Extra:
		{
		"bucket": "your-bucket-name",
		"aws_access_key_id": "YOUR_ACCESS_KEY",
		"aws_secret_access_key": "YOUR_SECRET_KEY",
		"endpoint_url": "https://s3.example.com"}
Поле bucket обязательно: оно читается из extras и используется в коде для загрузки файла.

## Как запустить DAG

1. В UI Airflow перейдите в Admin → Variables и установите значения всех переменных;
2. В UI Airflow перейдите в Admin → Connections и настройте все соединения;
3. Перейдите к DAG batch_inference_smartscore, убедитесь, что он включён (On/Off переключатель активен);
4. Нажмите Trigger DAG.
5. Дождитесь статуса Success у всех задач

В результате выполнения DAG результат сохраняется в public.smartscore_predict в базе данных.