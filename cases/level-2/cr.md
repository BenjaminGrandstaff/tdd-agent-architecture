# Add a list command to jenkins-job

There is no way to see which jobs exist without opening every file in `jobs/`.

Add `./jenkins-job list`. It prints one line per job file in `jobs/`, sorted by job name.
Each line has the job's name, its template and its repo, separated by spaces and padded
into columns like `./jenkins-job templates` does. With no job files it prints nothing and
exits successfully.
