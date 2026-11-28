from datetime import datetime, timedelta
import logging
import os
import pandas as pd
import joblib
import tempfile

from airflow import DAG
from airflow.models import Variable
from airflow.providers.amazon.aws.hooks.s3 import S3Hook
from airflow.operators.python import PythonOperator
from airflow.providers.postgres.hooks.postgres import PostgresHook
from botocore.exceptions import ClientError
from sqlalchemy import create_engine, text
import boto3

# -----------------------------------------------------------------
# Конфигурация
# -----------------------------------------------------------------
default_args = {
    'owner': 'student',
    'depends_on_past': False,
    'start_date': datetime(2024, 1, 1),
    'retries': 0,
    'retry_delay': timedelta(minutes=5),
}

S3_BUCKET = Variable.get("S3_BUCKET")
MODEL_KEY = Variable.get("MODEL_KEY")
INTERMEDIATE_FILE = "preprocessed_data.parquet"

PG_CONN_ID = "postgres_default"
S3_CONN_ID = "aws_default"

SCHEMA = "final_project"
TEST_TABLE = f"{SCHEMA}.smartscore_test_snapshot"
PRED_TABLE = f"public.smartscore_predict"
TABLE_NAME = PRED_TABLE.split(".")[-1]

access_key = Variable.get("S3_ACCESS_KEY_ID") 
secret_key = Variable.get("S3_SECRET_KEY")

log = logging.getLogger(__name__)


# -----------------------------------------------------------------
# Вспомогательные функции
# -----------------------------------------------------------------
def get_max_inference_date(**context):
    """Определяем дату инференса как MAX(record_date) в тестовой таблице."""
    pg_hook = PostgresHook(postgres_conn_id=PG_CONN_ID)
    sql = f"SELECT MAX(snapshot_date) AS max_date FROM {TEST_TABLE}"
    result = pg_hook.get_pandas_df(sql)
    max_date = result['max_date'].iloc[0]
    if pd.isna(max_date):
        raise ValueError("Не удалось определить дату инференса: в таблице нет данных.")
    log.info(f"Дата инференса определена как: {max_date}")
    context['ti'].xcom_push(key='inference_date', value=str(max_date))
    return str(max_date)


def check_model_exists(**context):
   
    if not access_key or not secret_key:
        log.error("Ключи доступа не найдены! Проверь переменные окружения S3_ACCESS_KEY_ID и S3_SECRET_KEY")
        raise ValueError("Нет ключей доступа")

    log.info(f"[CHECK] Проверка файла: s3://{S3_BUCKET}/{MODEL_KEY}")

    s3_client = boto3.client(
        's3',
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        endpoint_url='https://storage.yandexcloud.net',
        region_name='ru-central1'
    )

    try:
        response = s3_client.head_object(Bucket=S3_BUCKET, Key=MODEL_KEY)
        log.info(f"✅ Модель найдена! Размер: {response.get('ContentLength')} байт.")
        return True
    except ClientError as e:
        code = e.response['Error']['Code']
        log.error(f"❌ Ошибка доступа: {code} - {e.response['Error']['Message']}")
        raise


def run_preprocessing(**context):
    from preprocessing import preprocess_data

    df_encoded = preprocess_data(
        schema="final_project",
        pg_conn_id="postgres_default")

    s3 = boto3.client(
        's3',
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        endpoint_url='https://storage.yandexcloud.net', 
        region_name='ru-central1')
    
    buffer = df_encoded.to_parquet(index=False)
    key = f"{INTERMEDIATE_FILE}"
    s3.put_object(Bucket=S3_BUCKET, Key=key, Body=buffer)

    log.info(f"Промежуточные данные сохранены в s3://{S3_BUCKET}/{key}")


def batch_inference(**context):
    """
    1. Получаем дату инференса из XCom.
    2. Загружаем предобработанные данные из S3.
    3. Загружаем модель из S3, делаем predict.
    4. Добавляем inference_date.
    5. Проверяем, есть ли уже предсказания для этой даты.
    6. Если нет — пишем в витрину через to_sql (append).
    """
    inference_date = context['ti'].xcom_pull(task_ids='get_max_inference_date', key='inference_date')
    if not inference_date:
        raise ValueError("Дата инференса не получена из задачи get_max_inference_date")
    log.info(f"Выполняем инференс для даты: {inference_date}")

    # --- Загрузка предобработанных данных из S3 ---
    s3 = boto3.client(
        's3',
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        endpoint_url='https://storage.yandexcloud.net', 
        region_name='ru-central1'
    )
    key = f"{INTERMEDIATE_FILE}"

    # --- Загрузка предобработанных данных из S3 ---
    with tempfile.NamedTemporaryFile(delete=False, suffix='.parquet') as tmp_parquet:
        tmp_path = tmp_parquet.name

    try:
        s3.download_file(S3_BUCKET, key, tmp_path)
        df_encoded = pd.read_parquet(tmp_path)
    except ClientError as e:
        log.error(f"Ошибка чтения промежуточных данных из S3: {e}")
        raise
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    log.info(f"Загружено строк: {len(df_encoded)}")

    # --- Загрузка модели из S3 и инференс ---
    tmp_path = "/tmp/model.pkl"
    with open(tmp_path, "wb") as f:
        s3.download_fileobj(S3_BUCKET, MODEL_KEY, f)
    model = joblib.load(tmp_path)

    X = df_encoded.drop(columns=['id'], errors='ignore')
    y_pred = model.predict(X)

    df_encoded['prediction'] = y_pred
    df_encoded['inference_date'] = inference_date
    
    # --- Проверка: есть ли уже записи для этой даты в витрине ---
    pg_hook = PostgresHook(postgres_conn_id=PG_CONN_ID)
    
    check_sql = f"""
        SELECT COUNT(*) AS cnt
        FROM public.{TABLE_NAME}
        WHERE inference_date = %s
    """
    # Выполняем проверку через hook (возвращает кортеж)
    row = pg_hook.get_first(check_sql, parameters=(inference_date,))
    cnt = row[0] if row else 0

    if cnt > 0:
        log.warning(f"Для даты {inference_date} уже есть предсказания. Пропускаем запись.")
        return

    log.info(f"Записываем {len(df_encoded)} строк в public.{TABLE_NAME}")

    cols_to_write = ['id', 'prediction', 'inference_date']
    missing_cols = [c for c in cols_to_write if c not in df_encoded.columns]
    if missing_cols:
        raise ValueError(f"Отсутствуют колонки для записи: {missing_cols}")

    df_to_write = df_encoded[cols_to_write].copy()

    df_to_write['id'] = df_to_write['id'].astype(int)
    # Конвертируем нужные колонки датафрейма в список кортежей/списков
    rows_to_insert = [tuple(x) for x in df_to_write.values]

    upsert_sql = f"""
        INSERT INTO public.{TABLE_NAME} (id, prediction, inference_date)
        VALUES (%s, %s, %s)
        ON CONFLICT (id) 
        DO UPDATE SET 
            prediction = EXCLUDED.prediction,
            inference_date = EXCLUDED.inference_date;
    """

    # Выполняем через контекстный менеджер соединения pg_hook
    conn = pg_hook.get_conn()
    try:
        with conn.cursor() as cur:
            log.info("Запуск executemany с поддержкой ON CONFLICT...")
            cur.executemany(upsert_sql, rows_to_insert)
        conn.commit()
        log.info("Запись (UPSERT) успешно завершена.")
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


# -----------------------------------------------------------------
# DAG
# -----------------------------------------------------------------
with DAG(
    dag_id="batch_inference_smartscore",
    default_args=default_args,
    schedule_interval=timedelta(days=30),  
    catchup=False,
    max_active_runs=1,
) as dag:

    task_get_date = PythonOperator(
        task_id="get_max_inference_date",
        python_callable=get_max_inference_date,
    )

    task_check_model = PythonOperator(
        task_id="check_model_exists",
        python_callable=check_model_exists,
    )

    task_preprocess = PythonOperator(
        task_id="run_preprocessing",
        python_callable=run_preprocessing,
    )

    task_batch_inference = PythonOperator(
        task_id="batch_inference",
        python_callable=batch_inference,
    )

    # Зависимости задач
    task_get_date >> task_check_model >> task_preprocess >> task_batch_inference
