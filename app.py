# -*- coding: utf-8 -*-
from flask import Flask, render_template, request, redirect, session, flash, url_for
import psycopg2
from functools import wraps
from datetime import datetime

app = Flask(__name__)
app.secret_key = 'Тут_пароль_от_pgAdmin'
app.config['SESSION_TYPE'] = 'filesystem'

DB_CONFIG = {
    'dbname': 'BSBD',
    'user': 'employee_user',
    'password': '12345',
    'host': 'localhost',
    'port': '5432'
}

# Декоратор для проверки авторизации сотрудника
def staff_login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'staff_id' not in session:
            flash('Требуется авторизация', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def get_db_connection():
    """Создание подключения к БД"""
    conn = psycopg2.connect(**DB_CONFIG)
    conn.set_client_encoding('UTF8')
    return conn

# ========== МАРШРУТЫ ==========

@app.route('/')
def index():
    """Главная страница - редирект на дашборд или логин"""
    if 'staff_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Страница входа для сотрудников"""
    if request.method == 'POST':
        phone = request.form.get('phone')
        full_name = request.form.get('full_name')
        
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Ищем сотрудника по телефону и ФИО
            cursor.execute("""
                SELECT id_employee, full_name 
                FROM administrator 
                WHERE phone_number = %s AND full_name = %s
            """, (phone, full_name))
            
            staff = cursor.fetchone()
            
            if staff:
                # Сохраняем данные сотрудника в сессии
                session['staff_id'] = staff[0]
                session['staff_name'] = staff[1]
                session['login_time'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                
                flash(f'Добро пожаловать, {staff[1]}!', 'success')
                return redirect(url_for('dashboard'))
            else:
                flash('Сотрудник не найден. Проверьте телефон и ФИО', 'error')
                
            cursor.close()
            conn.close()
            
        except Exception as e:
            flash(f'Ошибка при входе: {str(e)}', 'error')
    
    return render_template('login.html')

@app.route('/logout')
def logout():
    """Выход из системы"""
    session.clear()
    flash('Вы вышли из системы', 'info')
    return redirect(url_for('login'))

@app.route('/dashboard')
@staff_login_required
def dashboard():
    """Главная панель сотрудника"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Получаем статистику
        cursor.execute("SELECT COUNT(*) FROM client")
        total_clients = cursor.fetchone()[0]
        
        cursor.execute("SELECT COUNT(*) FROM trainer")
        total_trainers = cursor.fetchone()[0]
        
        cursor.execute("SELECT COUNT(*) FROM subscription")
        total_subscriptions = cursor.fetchone()[0]
        
        cursor.execute("SELECT COUNT(*) FROM administrator")
        total_staff = cursor.fetchone()[0]
        
        # Получаем последние клиенты
        cursor.execute("""
            SELECT id_client, full_name, phone_number, date_part('year', age(current_date, '2000-01-01'::date)) 
            FROM client 
            ORDER BY id_client DESC 
            LIMIT 5
        """)
        recent_clients = cursor.fetchall()
        
        # Получаем последние абонементы
        cursor.execute("""
            SELECT s.subscription_id, c.full_name, s.date, s.price, t.full_name
            FROM subscription s
            JOIN client c ON s.client_id = c.id_client
            LEFT JOIN trainer t ON s.trainer_id = t.trainer_id
            ORDER BY s.date DESC
            LIMIT 5
        """)
        recent_subscriptions = cursor.fetchall()
        
        cursor.close()
        conn.close()
        
    except Exception as e:
        flash(f'Ошибка загрузки статистики: {str(e)}', 'error')
        total_clients = total_trainers = total_subscriptions = total_staff = 0
        recent_clients = []
        recent_subscriptions = []
    
    return render_template('dashboard.html',
                         staff_name=session.get('staff_name'),
                         total_clients=total_clients,
                         total_trainers=total_trainers,
                         total_subscriptions=total_subscriptions,
                         total_staff=total_staff,
                         recent_clients=recent_clients,
                         recent_subscriptions=recent_subscriptions)

# ========== КЛИЕНТЫ ==========

@app.route('/clients')
@staff_login_required
def clients():
    """Страница клиентов"""
    search_query = request.args.get('search', '')
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        if search_query:
            cursor.execute("""
                SELECT id_client, full_name, phone_number, gender, passport
                FROM client 
                WHERE full_name ILIKE %s OR phone_number ILIKE %s OR passport ILIKE %s
                ORDER BY full_name
            """, (f'%{search_query}%', f'%{search_query}%', f'%{search_query}%'))
        else:
            cursor.execute("""
                SELECT id_client, full_name, phone_number, gender, passport
                FROM client 
                ORDER BY full_name
            """)
        
        clients_list = cursor.fetchall()
        
        # Получаем статистику по абонементам для каждого клиента
        clients_with_stats = []
        for client in clients_list:
            cursor.execute("""
                SELECT COUNT(*), SUM(number_of_trainings), SUM(price)
                FROM subscription 
                WHERE client_id = %s
            """, (client[0],))
            stats = cursor.fetchone()
            
            clients_with_stats.append({
                'id': client[0],
                'name': client[1],
                'phone': client[2],
                'gender': client[3],
                'passport': client[4],
                'subscriptions_count': stats[0] or 0,
                'total_trainings': stats[1] or 0,
                'total_amount': stats[2] or 0
            })
        
        cursor.close()
        conn.close()
        
    except Exception as e:
        flash(f'Ошибка загрузки клиентов: {str(e)}', 'error')
        clients_with_stats = []
    
    return render_template('clients.html', 
                         clients=clients_with_stats, 
                         search_query=search_query)

@app.route('/clients/add', methods=['GET', 'POST'])
@staff_login_required
def add_client():
    """Добавление нового клиента"""
    if request.method == 'POST':
        full_name = request.form.get('full_name')
        phone_number = request.form.get('phone_number')
        gender = request.form.get('gender')
        passport = request.form.get('passport')
        
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Проверяем уникальность паспорта
            cursor.execute("SELECT id_client FROM client WHERE passport = %s", (passport,))
            if cursor.fetchone():
                flash('Клиент с таким паспортом уже существует', 'error')
                return redirect(url_for('add_client'))
            
            # Проверяем уникальность телефона
            cursor.execute("SELECT id_client FROM client WHERE phone_number = %s", (phone_number,))
            if cursor.fetchone():
                flash('Клиент с таким телефоном уже существует', 'error')
                return redirect(url_for('add_client'))
            
            # Вставляем данные без указания id (используется последовательность)
            cursor.execute("""
                INSERT INTO client (full_name, phone_number, gender, passport)
                VALUES (%s, %s, %s, %s)
            """, (full_name, phone_number, gender, passport))
            
            conn.commit()
            flash('Клиент успешно добавлен!', 'success')
            
            cursor.close()
            conn.close()
            
            return redirect(url_for('clients'))
            
        except psycopg2.IntegrityError as e:
            conn.rollback()
            if 'unique constraint' in str(e).lower():
                if 'passport' in str(e):
                    flash('Клиент с таким паспортом уже существует', 'error')
                elif 'phone_number' in str(e):
                    flash('Клиент с таким телефоном уже существует', 'error')
                elif 'client_pkey' in str(e):
                    # Ошибка последовательности - исправляем автоматически
                    try:
                        cursor.execute("SELECT setval('client_id_client_seq', (SELECT MAX(id_client) FROM client))")
                        conn.commit()
                        flash('Ошибка последовательности исправлена. Попробуйте снова.', 'warning')
                    except:
                        flash('Ошибка целостности данных. Обратитесь к администратору.', 'error')
                else:
                    flash('Клиент с такими данными уже существует', 'error')
            else:
                flash(f'Ошибка целостности данных: {str(e)}', 'error')
        except Exception as e:
            flash(f'Ошибка при добавлении клиента: {str(e)}', 'error')
    
    return render_template('add_client.html')

@app.route('/clients/edit/<int:client_id>', methods=['GET', 'POST'])
@staff_login_required
def edit_client(client_id):
    """Редактирование клиента"""
    if request.method == 'POST':
        full_name = request.form.get('full_name')
        phone_number = request.form.get('phone_number')
        gender = request.form.get('gender')
        
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Обновляем данные клиента
            cursor.execute("""
                UPDATE client 
                SET full_name = %s, phone_number = %s, gender = %s
                WHERE id_client = %s
            """, (full_name, phone_number, gender, client_id))
            
            conn.commit()
            flash('Данные клиента обновлены', 'success')
            
            cursor.close()
            conn.close()
            
            return redirect(url_for('clients'))
            
        except Exception as e:
            flash(f'Ошибка при обновлении данных: {str(e)}', 'error')
    
    # Получаем данные клиента для формы
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT id_client, full_name, phone_number, gender, passport
            FROM client WHERE id_client = %s
        """, (client_id,))
        
        client = cursor.fetchone()
        
        cursor.close()
        conn.close()
        
        if not client:
            flash('Клиент не найден', 'error')
            return redirect(url_for('clients'))
        
        client_data = {
            'id': client[0],
            'name': client[1],
            'phone': client[2],
            'gender': client[3],
            'passport': client[4]
        }
        
    except Exception as e:
        flash(f'Ошибка загрузки данных: {str(e)}', 'error')
        return redirect(url_for('clients'))
    
    return render_template('edit_client.html', client=client_data)

# ========== ТРЕНЕРЫ ==========

@app.route('/trainers')
@staff_login_required
def trainers():
    """Страница тренеров (только просмотр)"""
    search_query = request.args.get('search', '')
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        if search_query:
            cursor.execute("""
                SELECT trainer_id, full_name, phone_number, specialization, cost_of_training
                FROM trainer 
                WHERE full_name ILIKE %s OR specialization ILIKE %s
                ORDER BY full_name
            """, (f'%{search_query}%', f'%{search_query}%'))
        else:
            cursor.execute("""
                SELECT trainer_id, full_name, phone_number, specialization, cost_of_training
                FROM trainer 
                ORDER BY full_name
            """)
        
        trainers_list = cursor.fetchall()
        
        # Получаем статистику по клиентам для каждого тренера
        trainers_with_stats = []
        for trainer in trainers_list:
            cursor.execute("""
                SELECT COUNT(DISTINCT client_id) 
                FROM subscription 
                WHERE trainer_id = %s
            """, (trainer[0],))
            client_count = cursor.fetchone()[0]
            
            trainers_with_stats.append({
                'id': trainer[0],
                'name': trainer[1],
                'phone': trainer[2],
                'specialization': trainer[3],
                'cost': trainer[4],
                'client_count': client_count or 0
            })
        
        cursor.close()
        conn.close()
        
    except Exception as e:
        flash(f'Ошибка загрузки тренеров: {str(e)}', 'error')
        trainers_with_stats = []
    
    return render_template('trainers.html', 
                         trainers=trainers_with_stats, 
                         search_query=search_query)

# ========== АДМИНИСТРАТОРЫ ==========

@app.route('/administrators')
@staff_login_required
def administrators():
    """Страница администраторов (только просмотр)"""
    search_query = request.args.get('search', '')
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        if search_query:
            cursor.execute("""
                SELECT id_employee, full_name, phone_number
                FROM administrator 
                WHERE full_name ILIKE %s OR phone_number ILIKE %s
                ORDER BY full_name
            """, (f'%{search_query}%', f'%{search_query}%'))
        else:
            cursor.execute("""
                SELECT id_employee, full_name, phone_number
                FROM administrator 
                ORDER BY full_name
            """)
        
        admins = cursor.fetchall()
        
        admins_list = []
        for admin in admins:
            admins_list.append({
                'id': admin[0],
                'name': admin[1],
                'phone': admin[2],
                'is_current': admin[0] == session.get('staff_id')
            })
        
        cursor.close()
        conn.close()
        
    except Exception as e:
        flash(f'Ошибка загрузки администраторов: {str(e)}', 'error')
        admins_list = []
    
    return render_template('administrators.html', 
                         administrators=admins_list, 
                         search_query=search_query)

# ========== АБОНЕМЕНТЫ ==========

@app.route('/subscriptions')
@staff_login_required
def subscriptions():
    """Страница абонементов"""
    search_query = request.args.get('search', '')
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        base_query = """
            SELECT s.subscription_id, s.date, s.price, s.number_of_trainings, s.conditions,
                   c.full_name as client_name, c.phone_number as client_phone,
                   t.full_name as trainer_name,
                   a.full_name as admin_name,
                   p.parent_subscription_id
            FROM subscription s
            JOIN client c ON s.client_id = c.id_client
            LEFT JOIN trainer t ON s.trainer_id = t.trainer_id
            LEFT JOIN administrator a ON s.employee_id = a.id_employee
            LEFT JOIN subscription p ON s.parent_subscription_id = p.subscription_id
        """
        
        params = []
        
        if search_query:
            base_query += " WHERE c.full_name ILIKE %s OR t.full_name ILIKE %s OR s.conditions ILIKE %s"
            params = [f'%{search_query}%', f'%{search_query}%', f'%{search_query}%']
        
        base_query += " ORDER BY s.date DESC"
        
        cursor.execute(base_query, params)
        subscriptions = cursor.fetchall()
        
        subscriptions_list = []
        for sub in subscriptions:
            subscriptions_list.append({
                'id': sub[0],
                'date': sub[1],
                'price': sub[2],
                'trainings_left': sub[3],
                'conditions': sub[4],
                'client_name': sub[5],
                'client_phone': sub[6],
                'trainer_name': sub[7] or 'Не указан',
                'admin_name': sub[8] or 'Не указан',
                'is_renewal': sub[9] is not None
            })
        
        cursor.close()
        conn.close()
        
    except Exception as e:
        flash(f'Ошибка загрузки абонементов: {str(e)}', 'error')
        subscriptions_list = []
    
    return render_template('subscriptions.html', 
                         subscriptions=subscriptions_list, 
                         search_query=search_query)

@app.route('/subscriptions/add', methods=['GET', 'POST'])
@staff_login_required
def add_subscription():
    """Оформление нового абонемента"""
    if request.method == 'POST':
        client_id = request.form.get('client_id')
        trainer_id = request.form.get('trainer_id') or None  # Может быть пустым
        price = request.form.get('price')
        number_of_trainings = request.form.get('number_of_trainings')
        conditions = request.form.get('conditions')
        parent_subscription_id = request.form.get('parent_subscription_id')
        
        # Преобразуем пустую строку в None
        if parent_subscription_id == '':
            parent_subscription_id = None
        
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Оформляем абонемент с учетом NULL для parent_subscription_id
            if parent_subscription_id:
                cursor.execute("""
                    INSERT INTO subscription 
                    (client_id, employee_id, trainer_id, price, number_of_trainings, 
                     conditions, date, parent_subscription_id)
                    VALUES (%s, %s, %s, %s, %s, %s, CURRENT_DATE, %s)
                """, (client_id, session.get('staff_id'), trainer_id, price, 
                      number_of_trainings, conditions, parent_subscription_id))
            else:
                cursor.execute("""
                    INSERT INTO subscription 
                    (client_id, employee_id, trainer_id, price, number_of_trainings, 
                     conditions, date, parent_subscription_id)
                    VALUES (%s, %s, %s, %s, %s, %s, CURRENT_DATE, NULL)
                """, (client_id, session.get('staff_id'), trainer_id, price, 
                      number_of_trainings, conditions))
            
            conn.commit()
            flash('Абонемент успешно оформлен', 'success')
            
            cursor.close()
            conn.close()
            
            return redirect(url_for('subscriptions'))
            
        except Exception as e:
            flash(f'Ошибка при оформлении абонемента: {str(e)}', 'error')
    
    # Получаем списки клиентов и тренеров для формы
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT id_client, full_name FROM client ORDER BY full_name")
        clients = cursor.fetchall()
        
        cursor.execute("SELECT trainer_id, full_name FROM trainer ORDER BY full_name")
        trainers = cursor.fetchall()
        
        cursor.close()
        conn.close()
        
    except Exception as e:
        flash(f'Ошибка загрузки данных: {str(e)}', 'error')
        clients = []
        trainers = []
    
    return render_template('add_subscription.html', 
                         clients=clients, 
                         trainers=trainers)

@app.route('/subscriptions/edit/<int:subscription_id>', methods=['GET', 'POST'])
@staff_login_required
def edit_subscription(subscription_id):
    """Редактирование абонемента"""
    if request.method == 'POST':
        price = request.form.get('price')
        number_of_trainings = request.form.get('number_of_trainings')
        conditions = request.form.get('conditions')
        
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Обновляем абонемент
            cursor.execute("""
                UPDATE subscription 
                SET price = %s, number_of_trainings = %s, conditions = %s
                WHERE subscription_id = %s
            """, (price, number_of_trainings, conditions, subscription_id))
            
            conn.commit()
            flash('Абонемент обновлен', 'success')
            
            cursor.close()
            conn.close()
            
            return redirect(url_for('subscriptions'))
            
        except Exception as e:
            flash(f'Ошибка при обновлении абонемента: {str(e)}', 'error')
    
    # Получаем данные абонемента для формы
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT s.subscription_id, s.price, s.number_of_trainings, s.conditions,
                   c.full_name as client_name, t.full_name as trainer_name
            FROM subscription s
            JOIN client c ON s.client_id = c.id_client
            LEFT JOIN trainer t ON s.trainer_id = t.trainer_id
            WHERE s.subscription_id = %s
        """, (subscription_id,))
        
        subscription = cursor.fetchone()
        
        cursor.close()
        conn.close()
        
        if not subscription:
            flash('Абонемент не найден', 'error')
            return redirect(url_for('subscriptions'))
        
        subscription_data = {
            'id': subscription[0],
            'price': subscription[1],
            'trainings_left': subscription[2],
            'conditions': subscription[3],
            'client_name': subscription[4],
            'trainer_name': subscription[5]
        }
        
    except Exception as e:
        flash(f'Ошибка загрузки данных: {str(e)}', 'error')
        return redirect(url_for('subscriptions'))
    
    return render_template('edit_subscription.html', subscription=subscription_data)

# ========== КЛИЕНТ - АБОНЕМЕНТЫ ==========

@app.route('/client/<int:client_id>/subscriptions')
@staff_login_required
def client_subscriptions(client_id):
    """Просмотр абонементов конкретного клиента"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Получаем информацию о клиенте
        cursor.execute("SELECT full_name FROM client WHERE id_client = %s", (client_id,))
        client = cursor.fetchone()
        
        if not client:
            flash('Клиент не найден', 'error')
            return redirect(url_for('clients'))
        
        # Получаем все абонементы клиента
        cursor.execute("""
            SELECT s.subscription_id, s.date, s.price, s.number_of_trainings, 
                   s.conditions, t.full_name as trainer_name, a.full_name as admin_name
            FROM subscription s
            LEFT JOIN trainer t ON s.trainer_id = t.trainer_id
            LEFT JOIN administrator a ON s.employee_id = a.id_employee
            WHERE s.client_id = %s
            ORDER BY s.date DESC
        """, (client_id,))
        
        subscriptions = cursor.fetchall()
        
        cursor.close()
        conn.close()
        
        return render_template('client_subscriptions.html',
                             client_name=client[0],
                             subscriptions=subscriptions)
        
    except Exception as e:
        flash(f'Ошибка: {str(e)}', 'error')
        return redirect(url_for('clients'))

if __name__ == '__main__':
    # Создаем тестовых сотрудников, если их нет
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Проверяем, есть ли администраторы/сотрудники
        cursor.execute("SELECT COUNT(*) FROM administrator")
        count = cursor.fetchone()[0]
        
        if count == 0:
            print("Создаю тестовых сотрудников...")
            cursor.execute("""
                INSERT INTO administrator (phone_number, full_name) 
                VALUES 
                ('79111223344', 'Иванова Анна Петровна'),
                ('79222334455', 'Петров Сергей Иванович'),
                ('79333445566', 'Сидорова Мария Владимировна')
            """)
            conn.commit()
            print("Тестовые сотрудники созданы!")
        
        cursor.close()
        conn.close()
        
    except Exception as e:
        print(f"Ошибка при создании тестовых данных: {e}")
    
    app.run(debug=True, host='127.0.0.1', port=5000)