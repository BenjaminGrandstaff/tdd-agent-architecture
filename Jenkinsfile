// Runs the TDD pipeline's evaluation in Jenkins on k3s (see k3s-jenkins).
//
// Every build: builds the C++, Python and Rust images and runs the code-only tests (all
// levels, no model). With RUN_AGENTS ticked, it also runs the chosen cases with real
// agents; that needs a Jenkins "Secret text" credential named anthropic-api-key, and is
// billed to that API key.
//
// Each pipeline step runs in its own Podman container inside this pod. The pod settings
// match k3s-jenkins's Podman jobs: root here is an unprivileged user on the host
// (hostUsers: false), SYS_ADMIN applies only inside the pod, and SELinux confines it.
// NET_ADMIN, also only inside the pod, lets Podman bring up the loopback of each
// step's network-less container (--network none).
pipeline {
  agent {
    kubernetes {
      defaultContainer 'build'
      yaml '''
spec:
  hostUsers: false
  automountServiceAccountToken: false
  securityContext:
    seLinuxOptions: {type: container_engine_t, level: "s0:c165,c795"}
  containers:
  - name: build
    image: quay.io/podman/stable:latest
    command: [sleep]
    args: [infinity]
    securityContext:
      runAsUser: 0
      capabilities: {add: [SYS_ADMIN, NET_ADMIN]}
    env:
    - {name: STORAGE_DRIVER, value: overlay}
    - {name: STORAGE_OPTS, value: overlay.mountopt=nodev}
    - {name: GIT_CONFIG_COUNT, value: "1"}
    - {name: GIT_CONFIG_KEY_0, value: safe.directory}
    - {name: GIT_CONFIG_VALUE_0, value: "*"}
    resources:
      requests: {cpu: "1", memory: 4Gi}
      limits: {cpu: "6", memory: 8Gi}
    volumeMounts:
    - {name: podman-storage, mountPath: /var/lib/containers}
  volumes:
  - name: podman-storage
    emptyDir: {}
'''
    }
  }

  parameters {
    booleanParam(name: 'RUN_AGENTS', defaultValue: false,
                 description: 'Also run cases with real agents (needs the anthropic-api-key credential; billed to it)')
    string(name: 'CASES', defaultValue: 'level-1 level-2 level-3 level-4 level-5-vague level-5-red-baseline level-5-already-met',
           description: 'Cases to run with agents, from cases/')
  }

  options {
    timeout(time: 180, unit: 'MINUTES')
    buildDiscarder(logRotator(numToKeepStr: '20'))
    disableConcurrentBuilds()
  }

  triggers { pollSCM('H/5 * * * *') }

  stages {
    stage('Tools') {
      steps {
        sh '''
          dnf -q -y install python3 python3-pip git ctags >/dev/null
          python3 -m pip install -q -r requirements.txt pytest
        '''
      }
    }
    stage('Images') {
      steps {
        sh '''
          podman build -q -t tdd-cpp images/cpp
          podman build -q -t tdd-python images/python
          podman build -q -t tdd-rust images/rust
        '''
      }
    }
    stage('Schemas') {
      steps { sh 'python3 validate.py' }
    }
    stage('Code tests') {
      steps { sh 'python3 -m pytest -v --junitxml=pytest.xml tests' }
      post { always { archiveArtifacts artifacts: 'pytest.xml', allowEmptyArchive: true } }
    }
    stage('Agent runs') {
      when { expression { params.RUN_AGENTS } }
      steps {
        withCredentials([string(credentialsId: 'anthropic-api-key', variable: 'ANTHROPIC_API_KEY')]) {
          sh '''
            dnf -q -y install nodejs npm >/dev/null
            npm install -g -s @anthropic-ai/claude-code
            mkdir -p runs
            status=0
            for case in $CASES; do
              echo "== $case"
              python3 -m pipeline run --run "runs/$case" --case "cases/$case" | tee "runs/$case.txt" || status=1
            done
            python3 tools/summary.py runs | tee runs/summary.txt
            exit $status
          '''
        }
      }
      post {
        always {
          archiveArtifacts artifacts: 'runs/*.txt, runs/*/0*.json, runs/*/1*.json, runs/*/usage.jsonl', allowEmptyArchive: true
        }
      }
    }
  }
}
