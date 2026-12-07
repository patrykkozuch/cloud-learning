# S3 from the command line

The AWS CLI in the terminal already talks to the local AWS emulator — try `aws s3 ls`.
Nothing here touches a real AWS account.

1. Open `steps.sh`. Step 1 is done for you: read it.
2. Complete the two **TODO**s: enable versioning, then upload a changed `hello.txt`.
3. Click **Run steps.sh** (or type `bash steps.sh`). The last command prints the versions S3 keeps.
4. Click **Run checks**.

**Explore:** delete the object with `aws s3 rm s3://notes-bucket/hello.txt`, then list the
versions again. What did the delete actually do?
