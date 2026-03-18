pipeline {
    agent any

    stages {
        stage('Build') {
            steps {
                sh 'docker compose build'
            }
        }
        stage('Test') {
            steps {
                sh 'docker compose run --rm backend pytest -v'
            }
        }
        stage('Lint') {
            steps {
                sh 'docker compose run --rm backend flake8 --max-line-length=120 --exclude=migrations,venv .'
            }
        }
    }
    post {
        always {
            sh 'docker compose down'
        }
    }
}
