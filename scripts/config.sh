# Shared settings for every script. Run scripts from this folder: cd ~/insightflow/scripts
export PROJECT=insightflow
export AWS_REGION=${AWS_REGION:-us-east-1}
export AWS_DEFAULT_REGION=$AWS_REGION
export AWS_PAGER=""
export ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
export ART=${PROJECT}-artifacts-${ACCOUNT}        # code and config (made by 01)
export LAKE=${PROJECT}-lake-${ACCOUNT}            # raw / source / target / silver / gold (made by the stack)
export SECRET=${PROJECT}/keys                     # tokens and the dashboard password (made by 01)
export STACK=$PROJECT
export SM_ARN=arn:aws:states:${AWS_REGION}:${ACCOUNT}:stateMachine:${PROJECT}-daily

out() {  # read one CloudFormation output:  out CrmWebhookUrl
  aws cloudformation describe-stacks --stack-name $STACK --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text
}
