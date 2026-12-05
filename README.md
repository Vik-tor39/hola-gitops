# Hola GitOps

Aplicación web de ejemplo desplegada en Kubernetes con **Argo CD** siguiendo el enfoque **GitOps**: este repositorio es la fuente de verdad del estado del clúster. Argo CD observa la carpeta `k8s/` y sincroniza automáticamente el Deployment, el Service y el Horizontal Pod Autoscaler (HPA) cada vez que cambian en Git.

## Arquitectura

```
Desarrollador ── git push ──▶ GitHub (este repo)
                                  │
                                  │ Argo CD consulta el repo (polling o webhook)
                                  ▼
                 ┌──────────────── Clúster Kubernetes ────────────────┐
                 │  Argo CD ── sync automático ──▶ Deployment (2-5)   │
                 │                                  Service NodePort  │
                 │                                  HPA (CPU 50 %)    │
                 └─────────────────────────────────────────────────────┘
```

Argo CD funciona en modo *pull*: corre dentro del clúster y descarga los cambios, por lo que no se necesitan credenciales del clúster fuera de él.

## Tecnologías

| Componente | Uso |
|---|---|
| Python 3.12, Flask, Gunicorn | Aplicación web |
| Docker | Empaquetado de la imagen (`byc12/hola-gitops` en Docker Hub) |
| Kubernetes | Orquestación (probado en minikube) |
| Metrics Server | Métricas de CPU para el HPA |
| Argo CD | Entrega continua con GitOps |

## Estructura del repositorio

```
.
├── app/
│   ├── app.py               # Aplicación Flask
│   ├── requirements.txt
│   └── Dockerfile
├── k8s/                     # Manifiestos que observa Argo CD (path: k8s)
│   ├── deployment.yml
│   ├── service.yml
│   └── hpa.yml
├── argocd/
│   └── application.yml      # Definición declarativa de la Application de Argo CD
└── loadtest/
    └── carga.yml            # Generador de carga para probar el HPA (se aplica a mano)
```

`argocd/` y `loadtest/` están fuera de `k8s/` a propósito, para que Argo CD no los sincronice.

## La aplicación

| Endpoint | Descripción |
|---|---|
| `GET /` | JSON con el mensaje, la versión (`APP_VERSION`) y el nombre del Pod que responde |
| `GET /health` | Devuelve `OK`; lo usan las probes de Kubernetes |
| `GET /load?seconds=N` | Consume CPU durante N segundos (máximo 30; 5 por defecto) para provocar el escalado |

Variables de entorno: `APP_VERSION` (por defecto `v1`) y `POD_NAME` (por defecto el hostname). El servidor escucha en el puerto `5000`.

Ejecución local:

```bash
docker build -t byc12/hola-gitops:v1 app/
docker run --rm -p 5000:5000 byc12/hola-gitops:v1
curl http://localhost:5000/
```

## Recursos de Kubernetes

| Archivo | Recurso | Configuración principal |
|---|---|---|
| `k8s/deployment.yml` | Deployment `hola-gitops` | 2 réplicas, label/selector `app: hola-gitops`, puerto 5000, requests `100m` CPU y `64Mi`, limits `250m` CPU y `128Mi`, readiness y liveness probes en `/health` |
| `k8s/service.yml` | Service `hola-gitops` | Tipo NodePort, `port: 80` → `targetPort: 5000`, `nodePort: 30080`, selector `app: hola-gitops` |
| `k8s/hpa.yml` | HPA `hola-gitops` | Apunta al Deployment, mínimo 2 y máximo 5 réplicas, objetivo de 50 % de CPU, ventana de bajada de 60 s |

El objetivo del HPA se calcula sobre los *requests* de CPU, por eso el Deployment los define.

## Requisitos

- Docker
- Un clúster Kubernetes (por ejemplo, minikube) con **Metrics Server** habilitado
- `kubectl`
- Argo CD instalado en el clúster

## Despliegue

**1. Clúster y Metrics Server (minikube)**

```bash
minikube start --cpus=4 --memory=4096
minikube addons enable metrics-server
```

**2. Imagen**

La imagen debe estar publicada en un registro accesible por el clúster (aquí, Docker Hub público):

```bash
docker build -t byc12/hola-gitops:v1 app/
docker push byc12/hola-gitops:v1
```

**3. Argo CD**

```bash
kubectl create namespace argocd
kubectl apply -n argocd --server-side --force-conflicts \
  -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml

# Contraseña inicial del usuario admin
kubectl -n argocd get secret argocd-initial-admin-secret \
  -o jsonpath="{.data.password}" | base64 -d; echo

# UI en https://localhost:8080
kubectl port-forward svc/argocd-server -n argocd 8080:443
```

**4. Crear la Application**

Editar `repoURL` en `argocd/application.yml` con la URL de este repositorio y aplicarlo:

```bash
kubectl apply -f argocd/application.yml
```

Equivale a crear la aplicación desde la UI con estos valores:

| Campo | Valor |
|---|---|
| Repository URL | URL de este repositorio |
| Revision | `main` |
| Path | `k8s` |
| Cluster / Namespace | `https://kubernetes.default.svc` / `default` |
| Sync Policy | Automatic, con *Prune* y *Self Heal* |

**5. Acceder a la aplicación**

```bash
kubectl get deploy,pods,svc,hpa
minikube service hola-gitops --url
```

Con el driver Docker en Windows o macOS, la terminal que ejecuta `minikube service` debe quedar abierta mientras se usa la URL.

## Flujo de trabajo GitOps

1. Se modifica un manifiesto en `k8s/` (por ejemplo `APP_VERSION` o la imagen) y se hace push a `main`.
2. Argo CD detecta el cambio (polling cada ~3 minutos o webhook; también con *Refresh* en la UI) y marca la aplicación como `OutOfSync`.
3. Con la sincronización automática activada, aplica los cambios al clúster mediante un rolling update.
4. Para volver atrás basta un `git revert` y un push.

Con *Self Heal*, si alguien modifica un recurso gestionado directamente en el clúster, Argo CD lo restaura al estado de Git. Con *Prune*, los recursos eliminados del repositorio se eliminan también del clúster.

> Mientras el HPA esté activo, él controla el número de réplicas; cambiar `replicas` en Git no tendrá un efecto sostenido.

## Prueba del autoescalado

Terminal 1, observar el HPA:

```bash
kubectl get hpa hola-gitops -w
```

Terminal 2, generar carga dentro del clúster:

```bash
kubectl apply -f loadtest/carga.yml
```

El consumo de CPU supera el 50 % y el HPA aumenta las réplicas hasta un máximo de 5. Para terminar la prueba:

```bash
kubectl delete -f loadtest/carga.yml
```

Pasados uno o dos minutos las réplicas vuelven al mínimo de 2.

## Solución de problemas

| Síntoma | Causa probable | Solución |
|---|---|---|
| El HPA muestra `<unknown>` en TARGETS | Metrics Server no está activo o aún no recoge datos | `minikube addons enable metrics-server`, esperar 1-2 minutos y verificar con `kubectl top pods` |
| Pods en `ImagePullBackOff` | La imagen no existe o el repositorio en Docker Hub es privado | Publicar la imagen y dejar el repositorio público |
| Pods de carga en `StartError` al usar `kubectl run` | La terminal altera rutas y comillas del comando (por ejemplo, Git Bash o PowerShell en Windows) | Usar el manifiesto `loadtest/carga.yml` |
| La aplicación queda `OutOfSync` y no se aplica el cambio | Aún no se cumple el intervalo de polling | Pulsar *Refresh* en la UI o configurar un webhook |